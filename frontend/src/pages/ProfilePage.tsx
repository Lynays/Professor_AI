import { useProfileStore } from "../store/profileStore";

export default function ProfilePage(){

    const profile = useProfileStore(

        state=>state.profile

    );

    return(

        <div className="profilePage">

            <h1>

                Student Profile

            </h1>

            <pre>

                {

                    JSON.stringify(

                        profile,

                        null,

                        2

                    )

                }

            </pre>

        </div>

    );

}