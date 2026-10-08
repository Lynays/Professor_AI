import api from "./axios";
import type { Settings } from "../store/settingsStore";
export async function saveSettings(data: Settings): Promise<{ success: boolean }> {
    return (await api.post("/settings", {
        api_key: data.apiKey, model_name: data.model, use_local_model: data.local,
    })).data;
}
export async function loadSettings(): Promise<Settings | null> {
    const res = await api.get("/settings");
    if (!res.data.success) return null;
    return { apiKey: res.data.api_key ?? "", model: res.data.model_name ?? "", local: Boolean(res.data.use_local_model) };
}
