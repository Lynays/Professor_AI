import { useEffect, useRef } from "react";

import ChatHeader from "./ChatHeader";

import ChatBubble from "./ChatBubble";

import ChatInput from "./ChatInput";

import { useChatStore } from "../../store/chatStore";


interface Props{

    collapsed:boolean;

    setCollapsed:(value:boolean)=>void;

}



export default function ChatWindow({

    collapsed,

    setCollapsed

}:Props){



    const messages = useChatStore(

        state=>state.messages

    );



    const bottomRef = useRef<HTMLDivElement>(null);



    useEffect(()=>{


        bottomRef.current?.scrollIntoView({

            behavior:"smooth"

        });


    },[messages]);



    return(


        <div

            className="chatContainer"

        >



            <ChatHeader

                collapsed={collapsed}

                toggle={()=>{

                    setCollapsed(

                        !collapsed

                    );

                }}

            />



            {

                !collapsed &&

                <>


                    <div className="chatMessages">


                        {

                            messages.length===0

                            ?

                            (

                                <div className="emptyChat">

                                    Ask anything about this lecture.

                                </div>

                            )


                            :


                            messages.map((msg,index)=>(


                                <ChatBubble

                                    key={index}

                                    role={msg.role}

                                    content={msg.content}

                                />


                            ))

                        }



                        <div ref={bottomRef}/>


                    </div>



                    <ChatInput/>


                </>

            }


        </div>


    );

}