import api from "./axios";

export interface AskRequest{

    lecture_id:number;

    section:string;

    question:string;

}

export async function askQuestion(

    req:AskRequest

){

    const res=await api.post(

        "/chat/ask",

        req

    );

    return res.data;

}