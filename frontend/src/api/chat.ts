import api from "./axios";

export interface AskRequest{

    lecture_id:number;

    section_id:string;

    question:string;

}

export async function askQuestion(

    req:AskRequest

){

    const res=await api.post(

        "/chat",

        req

    );

    return res.data;

}