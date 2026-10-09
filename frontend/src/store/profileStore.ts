import { create } from "zustand";
import type { Profile } from "../api/profile";
interface ProfileStore {
    profile?: Profile; loading: boolean;
    setProfile: (profile: Profile) => void;
    updateProfile: (profile: Partial<Profile>) => void;
    setLoading: (loading: boolean) => void; clear: () => void;
}
export const useProfileStore = create<ProfileStore>(set => ({
    profile: undefined, loading: false,
    setProfile: profile => set({ profile }),
    updateProfile: update => set(state => ({ profile: state.profile ? { ...state.profile, ...update } : undefined })),
    setLoading: loading => set({ loading }), clear: () => set({ profile: undefined, loading: false }),
}));
