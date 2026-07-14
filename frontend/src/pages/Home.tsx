import { useNavigate } from "react-router-dom";
import { useState, useEffect, useRef } from "react";
import { useSettingsStore } from "../store/settingsStore";
import SettingsService from "../services/settingsService";

export default function Home() {

    const navigate = useNavigate();

    const settings = useSettingsStore(
        state => state.settings
    );

    const update = useSettingsStore(
        state => state.update
    );

    const models = [
        {
            name:"openai/gpt-5.5",
            icon:"🤖"
        },
        {
            name:"anthropic/claude-sonnet-4",
            icon:"🧠"
        },
        {
            name:"google/gemini-2.5-pro",
            icon:"💎"
        },
        {
            name:"deepseek/deepseek-r1",
            icon:"🚀"
        },
        {
            name:"deepseek/deepseek-v4-flash",
            icon:"🐳"
        }
    ];

    const [open,setOpen]=useState(false);

    const selectRef=useRef<HTMLDivElement>(null);

    useEffect(() => {

        async function load() {

            try {

                const data = await SettingsService.load();

                if (data) {

                    update(data);

                }

            }

            catch {

            }

        }

        load();

    }, []);

    useEffect(()=>{

        function close(e:MouseEvent){

            if(
                selectRef.current &&
                !selectRef.current.contains(e.target as Node)
            ){

                setOpen(false);

            }

        }

        window.addEventListener("click",close);

        return ()=>window.removeEventListener("click",close);

    },[]);

    async function save() {

        await SettingsService.save(

            settings

        );

        navigate("/lecture");

    }

    return (

        <div className="homeContainer">

            <div className="homeCard">

                <h1>

                    Professor AI

                </h1>

                <p>

                    AI Powered Personalized University Lecturer

                </p>

                <label>

                    OpenRouter API Key

                </label>

                <input

                    className="homeInput"

                    value={settings.apiKey}

                    onChange={(e)=>{

                        update({

                            apiKey:e.target.value

                        });

                    }}

                />

                <label>Model</label>

                <div
                    className="modelSelect"
                    ref={selectRef}
                >
                    <div
                        className="modelCurrent"
                        onClick={() => setOpen(!open)}
                    >
                        <span>
                            {models.find(m => m.name === settings.model)?.icon}
                        </span>

                        <span>
                            {settings.model}
                        </span>

                        <span>
                            {open ? "▲" : "▼"}
                        </span>
                    </div>

                    {open && (
                        <div className="modelMenu">

                            {models.map(model => (

                                <div
                                    key={model.name}
                                    className={
                                        settings.model === model.name
                                            ? "modelItem active"
                                            : "modelItem"
                                    }
                                    onClick={() => {

                                        update({
                                            model: model.name
                                        });

                                        setOpen(false);

                                    }}
                                >

                                    <span>{model.icon}</span>

                                    <span>{model.name}</span>

                                    {settings.model === model.name && <span>✓</span>}

                                </div>

                            ))}

                        </div>
                    )}

                </div>

                <div className="homeLocal">

                    <input

                        type="checkbox"

                        checked={settings.local}

                        onChange={(e)=>{

                            update({

                                local:e.target.checked

                            });

                        }}

                    />

                    Use Local Model

                </div>

                <button

                    className="homeButton"

                    onClick={save}

                >

                    Continue

                </button>

            </div>

        </div>

    );

}