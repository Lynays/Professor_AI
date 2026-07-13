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

        data: any

    ) {

        return await submitPractice(

            data

        );

    }

}

export default new PracticeService();