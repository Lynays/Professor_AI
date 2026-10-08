import type { Settings } from "../store/settingsStore";
import {

    loadSettings,

    saveSettings

} from "../api/settings";

class SettingsService {

    async load() {

        return await loadSettings();

    }

    async save(

        settings: Settings

    ) {

        return await saveSettings(

            settings

        );

    }

}

export default new SettingsService();