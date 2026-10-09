import axios from "axios";

const api = axios.create({
    baseURL: import.meta.env.VITE_API_BASE_URL || "/api",
    timeout: 1800000,
});

export function errorMessage(error: unknown): string {
    if (axios.isAxiosError(error)) {
        const detail: unknown = error.response?.data?.detail;
        return typeof detail === "string" ? detail : "请求失败，请检查输入或稍后重试";
    }
    return error instanceof Error ? error.message : "发生未知错误";
}

export function resourceURL(path: string): string {
    const base = api.defaults.baseURL || "/api";
    if (path.startsWith("/api/")) return `${base.replace(/\/$/, "")}/${path.slice(5)}`;
    return base.startsWith("http") ? new URL(path, base).toString() : path;
}

export default api;
