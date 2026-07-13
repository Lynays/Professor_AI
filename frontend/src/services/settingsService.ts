import {

    loadSettings,

    saveSettings

} from "../api/settings";

class SettingsService {

    async load() {

        return await loadSettings();

    }

    async save(

        settings: any

    ) {

        return await saveSettings(

            settings

        );

    }

}

export default new SettingsService();