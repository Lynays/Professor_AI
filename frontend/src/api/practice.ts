import api from "./axios";
export interface PracticeQuestion { id: number; difficulty: string; knowledge_point: string; question: string }
export interface GeneratedPractice { practice_id: number; questions: PracticeQuestion[] }
export interface PracticeSubmission { practice_id: number; answers: { question_id: number; answer: string }[] }
export interface PracticeResult {
    practice_id: number; score: number; passed: boolean; explanation: string;
    questions: { question_id: number; score: number; explanation: string; reference_answer: string }[];
}
export async function generatePractice(lectureId: number): Promise<GeneratedPractice> {
    return (await api.post("/practice/generate", { lecture_id: lectureId })).data;
}
export async function submitPractice(data: PracticeSubmission): Promise<PracticeResult> {
    return (await api.post("/practice/submit", data)).data;
}
