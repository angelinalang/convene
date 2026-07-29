# server.py

from fastapi import FastAPI, WebSocket

app = FastAPI()

clients = {}

@app.websocket("/ws/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    await websocket.accept()

    clients[client_id] = websocket

    print(f"{client_id} connected")

    try:
        while True:
            message = await websocket.receive_text()
            print(message)

            for name, client in clients.items():
                if name != client_id:
                    await client.send_text(
                        f"{client_id}: {message}"
                    )

    except Exception:
        print(f"{client_id} disconnected")
        clients.pop(client_id, None)