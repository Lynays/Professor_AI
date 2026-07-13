import api from "./axios";

export interface StartLectureRequest{

    prompt:string;

    pdf?:File;

    api_key:string;

    model:string;

    local:boolean;

}

export async function startLecture(

    req:StartLectureRequest

){

    const form=new FormData();

    form.append(

        "prompt",

        req.prompt

    );

    form.append(

        "api_key",

        req.api_key

    );

    form.append(

        "model",

        req.model

    );

    form.append(

        "local",

        String(req.local)

    );

    if(req.pdf){

        form.append(

            "pdf",

            req.pdf

        );

    }

    const res=await api.post(

        "/lecture/start",

        form,

        {

            headers:{

                "Content-Type":

                "multipart/form-data"

            }

        }

    );

    return res.data;

}