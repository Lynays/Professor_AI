import api from "./axios";

export async function generatePractice(

    lectureId:number

){

    const res=await api.post(

        "/practice/generate",

        {

            lecture_id:lectureId

        }

    );

    return res.data;

}

export async function submitPractice(

    data:any

){

    const res=await api.post(

        "/practice/submit",

        data

    );

    return res.data;

}