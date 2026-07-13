import { useEffect, useRef } from "react";

import ChatHeader from "./ChatHeader";

import ChatBubble from "./ChatBubble";

import { useChatStore } from "../../store/chatStore";
import ChatInput from "./ChatInput";
export default function ChatWindow(){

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

<div className="chatContainer">

<ChatHeader/>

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

</div>

    );

}