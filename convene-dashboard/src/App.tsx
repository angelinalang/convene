import { useEffect, useState } from 'react'
import './App.css'

function App() {
  const [status, setStatus] = useState("Disconnected")
  const [messages, setMessages] = useState<string[]>([]);
  const [socket, setSocket] = useState<WebSocket | null>(null);
  
  useEffect(() => {
    const clientId =
      new URLSearchParams(window.location.search)
      .get("id") || "dashboard";

    const ws = new WebSocket(
      `ws://localhost:8000/ws/${clientId}`
    );
    
    ws.onopen = () => {
      console.log("Connected");
      setStatus("Connected");
    };
    
    ws.onmessage = (event) => {
      console.log("Received:", event.data);

      setMessages((current) => [
        ...current,
        event.data,
      ]);
    };
    
    ws.onclose = () => {
      console.log("Disconnected");
      setStatus("Disconnected");
    };
    
    ws.onerror = (error) => {
      console.error(error);
    };
    
    setSocket(ws);
    
    return () => {
      ws.close();
    };
  }, []);
  
  const sendPing = () => {
    if (!socket) {
      return;
    }
    
    socket.send(
      JSON.stringify({
        type: "ping",
        from: "dashboard",
      })
    );
  };
  
  return (
    <>
      <section id="center">
        <div>
          <h1>Convene Dashboard</h1>
          <p>
            <strong>Status:</strong> {status}
          </p>
        </div>
        <button
          type="button"
          className="counter"
          onClick={sendPing}
        >
          Send Ping
        </button>

        <h2>Messages</h2>

      <ul>
        {messages.map((message, index) => (
          <li key={index}>{message}</li>
        ))}
      </ul>
      </section>
    </>
  )
}

export default App
