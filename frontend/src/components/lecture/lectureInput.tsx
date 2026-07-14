import { useRef, useState } from "react";

import { useSettingsStore } from "../../store/settingsStore";
import { useLectureStore } from "../../store/lectureStore";

import LectureService from "../../services/lectureService";

export default function LectureInput() {

    const [prompt, setPrompt] = useState("");

    const [pdf, setPDF] = useState<File>();

    const fileInput = useRef<HTMLInputElement>(null);

    const settings = useSettingsStore(
        state => state.settings
    );

    const loading = useLectureStore(
        state => state.loading
    );

    console.log("Lecture settings:", settings);

    const startLecture = async () => {

        console.log("Lecture settings:", settings);

        if (prompt.trim() === "") return;

        try {

            await LectureService.start(

                prompt,

                pdf,

                settings.apiKey,

                settings.model,

                settings.local

            );

            setPrompt("");

            setPDF(undefined);

        } catch (err) {

            console.error(err);

            alert("Failed to start lecture.");

        }

    };

    return (

        <div className="lectureInputContainer">

            <input

                type="file"

                hidden

                accept=".pdf"

                ref={fileInput}

                onChange={(e) => {

                    if (e.target.files?.length) {

                        setPDF(

                            e.target.files[0]

                        );

                    }

                }}

            />

            <button

                className="uploadButton"

                onClick={() => {

                    fileInput.current?.click();

                }}

            >

                +

            </button>

            <textarea

                className="lecturePrompt"

                placeholder="Describe what you want to learn..."

                value={prompt}

                onChange={(e) => {

                    setPrompt(e.target.value);

                }}

                onKeyDown={(e) => {

                    if (

                        e.key === "Enter" &&

                        !e.shiftKey

                    ) {

                        e.preventDefault();

                        startLecture();

                    }

                }}

            />

            <button

                className="lectureButton"

                disabled={loading}

                onClick={startLecture}

            >

                {

                    loading

                        ?

                        "Generating..."

                        :

                        "Start"

                }

            </button>

        </div>

    );

}