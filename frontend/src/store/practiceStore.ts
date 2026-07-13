import { create } from "zustand";

interface PracticeStore{

    practiceId?:number;

    passed:boolean;

    score:number;

    setResult:(

        id:number,

        score:number,

        passed:boolean

    )=>void;

}

export const usePracticeStore=create<PracticeStore>((set)=>({

    practiceId:undefined,

    passed:false,

    score:0,

    setResult:(id,score,passed)=>

        set({

            practiceId:id,

            score,

            passed

        })

}));