from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import time
import json
import os # <-- NUEVO
from typing import Optional
from dotenv import load_dotenv # <-- NUEVO

# Cargar las variables del archivo .env al sistema
load_dotenv()

# SDKs de Azure
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from azure.ai.agents.models import ListSortOrder, ToolOutput

# Tu módulo local
from bcrp_api import BCRPClient

# ==========================================
# 1. CONFIGURACIÓN INICIAL Y HERRAMIENTAS
# ==========================================
app = FastAPI(
    title="API de Agente Financiero",
    description="Backend para interactuar con el agente de Azure AI y datos del BCRP",
    version="1.0.0"
)

# Leemos las credenciales de forma segura desde el entorno
endpoint_seguro = os.getenv("AZURE_ENDPOINT")
AGENT_ID = os.getenv("AZURE_AGENT_ID")

# Verificamos que las variables existan para evitar errores silenciosos
if not endpoint_seguro or not AGENT_ID:
    raise ValueError("Faltan credenciales en el archivo .env")

# Inicializamos el cliente de Azure
project_client = AIProjectClient(
    credential=DefaultAzureCredential(),
    endpoint=endpoint_seguro
)
# ID de tu agente en Azure
AGENT_ID = "asst_pqsKGLEFqwsHI25ZelB0X81I"

def obtener_datos_bcrp(tipo_consulta: str) -> str:
    """Función puente para la herramienta del BCRP"""
    client = BCRPClient()
    if tipo_consulta == "tipo_cambio":
        data = client.get_tipo_cambio()
    elif tipo_consulta == "tasas":
        data = client.get_tasas_interes()
    elif tipo_consulta == "inflacion":
        data = client.get_inflacion()
    else:
        return "Error: Consulta no válida."
    return client.format_for_prompt(data) if data else "No se encontraron datos."

# ==========================================
# 2. MODELOS DE DATOS (Entrada/Salida)
# ==========================================
class ChatRequest(BaseModel):
    mensaje: str
    thread_id: Optional[str] = None  # Permite mantener la memoria de la conversación

class ChatResponse(BaseModel):
    respuesta: str
    thread_id: str

# ==========================================
# 3. ENDPOINT PRINCIPAL (/chat)
# ==========================================
@app.post("/chat", response_model=ChatResponse)
def conversar_con_agente(request: ChatRequest):
    try:
        # 3.1 Manejo de Hilos (Memoria)
        if request.thread_id:
            thread_id = request.thread_id
        else:
            thread = project_client.agents.threads.create()
            thread_id = thread.id

        # 3.2 Enviar el mensaje del usuario
        project_client.agents.messages.create(
            thread_id=thread_id,
            role="user",
            content=request.mensaje
        )

        # 3.3 Iniciar la ejecución
        run = project_client.agents.runs.create(
            thread_id=thread_id,
            agent_id=AGENT_ID
        )

        # 3.4 Bucle de Orquestación (Polling)
        while run.status in ["queued", "in_progress", "requires_action"]:
            time.sleep(1)
            run = project_client.agents.runs.get(thread_id=thread_id, run_id=run.id)
            
            # Si el agente necesita usar tu código Python
            if run.status == "requires_action":
                tool_calls = run.required_action.submit_tool_outputs.tool_calls
                tool_outputs = []
                
                for tool_call in tool_calls:
                    if tool_call.function.name == "obtener_datos_bcrp":
                        args = json.loads(tool_call.function.arguments)
                        resultado = obtener_datos_bcrp(tipo_consulta=args.get("tipo_consulta"))
                        
                        tool_outputs.append(
                            ToolOutput(
                                tool_call_id=tool_call.id,
                                output=resultado
                            )
                        )
                
                # Devolver los datos del BCRP al agente
                run = project_client.agents.runs.submit_tool_outputs(
                    thread_id=thread_id,
                    run_id=run.id,
                    tool_outputs=tool_outputs
                )

        # 3.5 Extraer la respuesta final (Corregido para manejar ItemPaged)
        if run.status == "completed":
            messages = project_client.agents.messages.list(thread_id=thread_id, order=ListSortOrder.ASCENDING)
            
            # Recorremos el iterador de Azure para encontrar el último texto del asistente
            respuesta_final = "No se pudo obtener la respuesta."
            for msg in messages:
                if msg.role == "assistant" and msg.text_messages:
                    respuesta_final = msg.text_messages[-1].text.value
                    
            return ChatResponse(respuesta=respuesta_final, thread_id=thread_id)
        else:
            raise HTTPException(status_code=500, detail=f"La ejecución falló: {run.last_error}")

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))