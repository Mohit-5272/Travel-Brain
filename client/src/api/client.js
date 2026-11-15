import axios from "axios";

const api = axios.create({
  baseURL: "/api",
  withCredentials: true,
  headers: { "Content-Type": "application/json" },
});

export async function planTrip(message, threadId) {
  const res = await api.post("/travel", { message, thread_id: threadId });
  return res.data;
}

export async function getConfig() {
  const res = await api.get("/config");
  return res.data;
}

export async function saveConfig(data) {
  const res = await api.post("/config", data);
  return res.data;
}

export async function resetConfig() {
  const res = await api.delete("/config");
  return res.data;
}

export async function checkHealth() {
  const res = await axios.get("/health", { withCredentials: true });
  return res.data;
}
