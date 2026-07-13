import api from "./axios";

export async function saveSettings(data: any) {

    const res = await api.post("/settings", {
        api_key: data.apiKey,
        model_name: data.model,
        use_local_model: data.local,
    });

    return res.data;
}

export async function loadSettings() {

    const res = await api.get("/settings");

    return {
        apiKey: res.data.api_key,
        model: res.data.model_name,
        local: res.data.use_local_model,
    };
}