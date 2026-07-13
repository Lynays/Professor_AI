import { create } from "zustand";

export interface Profile {

    learningStyle: string;

    level: string;

    weaknesses: string[];

    strengths: string[];

}

interface ProfileStore {

    profile?: Profile;

    loading: boolean;

    setProfile: (profile: Profile) => void;

    updateProfile: (profile: Partial<Profile>) => void;

    setLoading: (loading: boolean) => void;

    clear: () => void;

}

export const useProfileStore = create<ProfileStore>((set) => ({

    profile: undefined,

    loading: false,

    setProfile: (profile) =>

        set({

            profile

        }),

    updateProfile: (profile) =>

        set((state) => ({

            profile: state.profile

                ? {

                    ...state.profile,

                    ...profile

                }

                : undefined

        })),

    setLoading: (loading) =>

        set({

            loading

        }),

    clear: () =>

        set({

            profile: undefined,

            loading: false

        })

}));