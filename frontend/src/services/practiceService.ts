import type { PracticeSubmission } from "../api/practice";
import {

    generatePractice,

    submitPractice

} from "../api/practice";

class PracticeService {

    async generate(

        lectureId: number

    ) {

        return await generatePractice(

            lectureId

        );

    }

    async submit(

        data: PracticeSubmission

    ) {

        return await submitPractice(

            data

        );

    }

}

export default new PracticeService();