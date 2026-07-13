import { create } from "zustand";

interface Settings {

    apiKey: string;

    model: string;

    local: boolean;

}

interface SettingsStore {

    settings: Settings;

    update: (

        settings: Partial<Settings>

    ) => void;

}

export const useSettingsStore = create<SettingsStore>((set) => ({

    settings: {

        apiKey: "",

        model: "",

        local: false

    },

    update: (

        settings

    ) =>

        set(

            state => ({

                settings: {

                    ...state.settings,

                    ...settings

                }

            })

        )

}));