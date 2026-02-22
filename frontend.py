import chainlit as cl
import requests

# La URL de tu API local
API_URL = "http://localhost:8000/chat"

@cl.on_chat_start
async def iniciar_chat():
    """Se ejecuta cada vez que un usuario abre la página o refresca el chat."""
    # Inicializamos la memoria del chat en nulo
    cl.user_session.set("thread_id", None)
    
    # Mensaje de bienvenida
    await cl.Message(
        content="¡Hola! Soy tu asistente financiero inteligente. Puedes preguntarme sobre el tipo de cambio, inflación o tasas de interés del BCRP."
    ).send()

@cl.on_message
async def procesar_mensaje(message: cl.Message):
    """Se ejecuta cada vez que el usuario envía un mensaje."""
    
    # Recuperamos el ID de la conversación para mantener la memoria
    thread_id = cl.user_session.get("thread_id")
    
    # Preparamos los datos para enviar a tu API de FastAPI
    payload = {
        "mensaje": message.content,
        "thread_id": thread_id
    }
    
    # Creamos un mensaje vacío en la UI que mostrará un loader de "escribiendo..."
    msg_ui = cl.Message(content="")
    await msg_ui.send()
    
    try:
        # Hacemos la petición POST a tu backend
        respuesta_api = requests.post(API_URL, json=payload)
        respuesta_api.raise_for_status() # Lanza error si la API falla
        
        datos = respuesta_api.json()
        
        # Guardamos el nuevo thread_id para que el agente recuerde el contexto
        cl.user_session.set("thread_id", datos["thread_id"])
        
        # Actualizamos la interfaz con la respuesta final del agente
        msg_ui.content = datos["respuesta"]
        await msg_ui.update()
        
    except requests.exceptions.ConnectionError:
        msg_ui.content = "❌ Error: No se pudo conectar al backend. ¿Está corriendo Uvicorn en el puerto 8000?"
        await msg_ui.update()
    except Exception as e:
        msg_ui.content = f"❌ Ocurrió un error en la comunicación: {str(e)}"
        await msg_ui.update()