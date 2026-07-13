import {

    getProfile,

    updateProfile

} from "../api/profile";

class ProfileService {

    async load() {

        return await getProfile();

    }

    async save(

        profile: any

    ) {

        return await updateProfile(

            profile

        );

    }

}

export default new ProfileService();