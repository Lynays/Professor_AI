import api from "./axios";

export async function getProfile(){

    const res=await api.get(

        "/profile"

    );

    return res.data;

}

export async function updateProfile(

    profile:any

){

    const res=await api.put(

        "/profile",

        profile

    );

    return res.data;

}