import type { Profile } from "../api/profile";
import {

    getProfile,

    updateProfile

} from "../api/profile";

class ProfileService {

    async load() {

        return await getProfile();

    }

    async save(

        profile: Profile

    ) {

        return await updateProfile(

            profile

        );

    }

}

export default new ProfileService();