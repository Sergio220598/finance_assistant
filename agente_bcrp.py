import time
import json
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from azure.ai.agents.models import ListSortOrder, ToolOutput

# ---------------------------------------------------------
# 1. TU FUNCIÓN PUENTE Y TU CLASE BCRP
# (Asegúrate de tener BCRPClient importado o definido arriba)
# ---------------------------------------------------------
from bcrp_api import BCRPClient

def obtener_datos_bcrp(tipo_consulta: str) -> str:
    """Extrae la información usando tu código original."""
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

# 2. DEFINIR LA ESTRUCTURA DE LA HERRAMIENTA PARA AZURE
bcrp_tool = {
    "type": "function",
    "function": {
        "name": "obtener_datos_bcrp",
        "description": "Obtiene datos económicos de Perú desde el BCRP. Úsala siempre que pregunten por el precio del dólar, inflación o tasas.",
        "parameters": {
            "type": "object",
            "properties": {
                "tipo_consulta": {
                    "type": "string", 
                    "enum": ["tipo_cambio", "tasas", "inflacion"]
                }
            },
            "required": ["tipo_consulta"]
        }
    }
}

# ---------------------------------------------------------
# 3. INICIALIZAR EL CLIENTE Y ACTUALIZAR TU AGENTE
# ---------------------------------------------------------
project = AIProjectClient(
    credential=DefaultAzureCredential(),
    endpoint="https://recreb22-0283-resource.services.ai.azure.com/api/projects/recreb22-0283"
)

# Recuperamos tu agente existente y le "enseñamos" la herramienta
agent = project.agents.update_agent(
    agent_id="asst_pqsKGLEFqwsHI25ZelB0X81I",
    tools=[bcrp_tool]
)

thread = project.agents.threads.create()
print(f"Created thread, ID: {thread.id}")

# Modificamos el mensaje para provocar que use la herramienta
message = project.agents.messages.create(
    thread_id=thread.id,
    role="user",
    content="Hola, ¿cuál es el tipo de cambio del dólar actual según el BCRP?"
)

# ---------------------------------------------------------
# 4. EL BUCLE DE EJECUCIÓN (ORQUESTACIÓN)
# ---------------------------------------------------------
# Usamos 'create' en lugar de 'create_and_process' para controlar el flujo
run = project.agents.runs.create(
    thread_id=thread.id,
    agent_id=agent.id
)

print("Procesando la solicitud...")

# Bucle para revisar el estado de la ejecución
while run.status in ["queued", "in_progress", "requires_action"]:
    time.sleep(1) # Esperamos 1 segundo antes de volver a consultar
    run = project.agents.runs.get(thread_id=thread.id, run_id=run.id)
    
    # ¡Aquí es donde la magia ocurre! El agente nos pide datos.
    if run.status == "requires_action":
        print("El agente ha pausado y está solicitando datos del BCRP...")
        
        # Extraemos las herramientas que el agente quiere usar
        tool_calls = run.required_action.submit_tool_outputs.tool_calls
        tool_outputs = []
        
        for tool_call in tool_calls:
            if tool_call.function.name == "obtener_datos_bcrp":
                # El agente nos dice qué parámetro dedujo (ej. {"tipo_consulta": "tipo_cambio"})
                args = json.loads(tool_call.function.arguments)
                print(f"-> Ejecutando función local con parámetros: {args}")
                
                # Ejecutamos tu código en Python
                resultado = obtener_datos_bcrp(tipo_consulta=args.get("tipo_consulta"))
                
                # Empaquetamos el resultado
                tool_outputs.append(
                    ToolOutput(
                        tool_call_id=tool_call.id,
                        output=resultado
                    )
                )
        
        # Le enviamos los datos frescos de vuelta al agente para que reanude
        print("-> Datos obtenidos. Devolviendo al agente para que redacte la respuesta final...")
        run = project.agents.runs.submit_tool_outputs(
            thread_id=thread.id,
            run_id=run.id,
            tool_outputs=tool_outputs
        )

# ---------------------------------------------------------
# 5. MOSTRAR LOS RESULTADOS FINALES
# ---------------------------------------------------------
if run.status == "failed":
    print(f"Run failed: {run.last_error}")
elif run.status == "completed":
    messages = project.agents.messages.list(thread_id=thread.id, order=ListSortOrder.ASCENDING)
    for msg in messages:
        if msg.text_messages:
            print(f"\n{msg.role.upper()}: {msg.text_messages[-1].text.value}")