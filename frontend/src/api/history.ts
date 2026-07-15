import api from "./axios";

export interface LectureHistoryItem {
    id: number;
    title: string;
    createdAt: string;
}

export interface PDFHistoryItem {
    id: number;
    filename: string;
    path: string;
}

export async function fetchLectureHistory(): Promise<LectureHistoryItem[]> {
    const res = await api.get("/history/lectures");
    return res.data;
}

export async function fetchPDFHistory(): Promise<PDFHistoryItem[]> {
    const res = await api.get("/history/pdfs");
    return res.data;
}