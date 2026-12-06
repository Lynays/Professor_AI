import api from "./axios";
export interface PracticeQuestion { id: number; difficulty: string; knowledge_point: string; question: string }
export interface GeneratedPractice { practice_id: number; questions: PracticeQuestion[] }
export interface PracticeSubmission { practice_id: number; answers: { question_id: number; answer: string }[] }
export interface PracticeResult {
    practice_id: number; score: number; passed: boolean; explanation: string;
    questions: { question_id: number; score: number; explanation: string; reference_answer: string }[];
}
export interface PracticeHistorySummary {
    practice_id: number; status: string; total_score: number; passed: boolean; created_at: string;
}
export interface PracticeLatestQuestion extends PracticeQuestion {
    student_answer?: string | null;
    score?: number | null;
    explanation?: string | null;
    reference_answer?: string | null;
}
export interface PracticeLatestDetail {
    practice_id: number;
    status: string;
    total_score: number;
    passed: boolean;
    explanation: string;
    created_at: string;
    questions: PracticeLatestQuestion[];
}
export interface LecturePracticeState {
    lecture_id: number;
    latest: PracticeLatestDetail | null;
    history: PracticeHistorySummary[];
}
export interface PracticeSaveAnswersResponse {
    success: boolean;
    practice_id: number;
    status: string;
}
export async function fetchLecturePractice(lectureId: number): Promise<LecturePracticeState> {
    return (await api.get(`/practice/lecture/${lectureId}`)).data;
}
export async function generatePractice(lectureId: number): Promise<GeneratedPractice> {
    return (await api.post("/practice/generate", { lecture_id: lectureId })).data;
}
export async function savePracticeAnswers(data: PracticeSubmission): Promise<PracticeSaveAnswersResponse> {
    return (await api.post("/practice/save-answers", data)).data;
}
export async function submitPractice(data: PracticeSubmission): Promise<PracticeResult> {
    return (await api.post("/practice/submit", data)).data;
}
