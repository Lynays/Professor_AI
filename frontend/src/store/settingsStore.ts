import { create } from "zustand";
import { persist } from "zustand/middleware";

export interface Settings {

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

export const useSettingsStore = create<SettingsStore>()(

    persist(

        (set) => ({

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

        }),

        {
            name: "professorai-settings-v2",
            partialize: state => ({ settings: { ...state.settings, apiKey: "" } }),
        }

    )

);
