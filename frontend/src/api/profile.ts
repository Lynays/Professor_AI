import api from "./axios";
export interface Profile {
    nickname: string; major: string; language: string; difficulty: string;
    learning_style: string; strengths: string; weaknesses: string;
}
export interface LearningProfile {
    mastered: string[]; weak: string[]; misconceptions: string[];
    learning_style: string; preferred_examples: string; difficulty: string; teaching_speed: string;
}
export async function getProfile(): Promise<Profile> { return (await api.get("/profile")).data; }
export async function updateProfile(profile: Profile): Promise<{ success: boolean }> {
    return (await api.put("/profile", profile)).data;
}
export async function getLearningProfile(): Promise<{ profile: LearningProfile | null }> {
    return (await api.get("/profile/learning")).data;
}
