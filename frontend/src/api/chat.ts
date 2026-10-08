import api from "./axios";
export interface AskRequest { lecture_id: number; section_id: number | null; question: string }
export async function askQuestion(req: AskRequest): Promise<{ answer: string }> {
    return (await api.post("/chat", req)).data;
}
