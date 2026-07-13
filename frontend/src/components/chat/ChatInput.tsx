import { useState, useRef } from "react";

import ChatService from "../../services/chatService";


export default function ChatInput() {

    const [prompt, setPrompt] = useState("");

    const textareaRef = useRef<HTMLTextAreaElement>(null);


    const send = async () => {

        if (prompt.trim() === "") return;


        try {

            await ChatService.ask(
                prompt
            );


            setPrompt("");


            if(textareaRef.current){

                textareaRef.current.style.height="auto";

            }

        }

        catch(err){

            console.error(err);

        }

    };


    return (

        <div className="chatInputContainer">


            <textarea

                ref={textareaRef}

                className="promptInput"

                placeholder="Ask anything about this lecture..."

                value={prompt}


                onChange={(e)=>{


                    setPrompt(
                        e.target.value
                    );


                    e.target.style.height="auto";


                    e.target.style.height =
                        Math.min(
                            e.target.scrollHeight,
                            160
                        )
                        +"px";


                }}


                onKeyDown={(e)=>{


                    if(

                        e.key==="Enter"

                        &&

                        !e.shiftKey

                    ){

                        e.preventDefault();

                        send();

                    }


                }}

            />


            <button

                className="sendButton"

                onClick={send}

            >

                ↑

            </button>


        </div>

    );

}