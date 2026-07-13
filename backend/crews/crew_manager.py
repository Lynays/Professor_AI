from backend.crews.lecture_crew import LectureCrew
from backend.crews.practice_crew import PracticeCrew
from backend.crews.profile_crew import ProfileCrew

class CrewManager:

    @staticmethod
    def lecture():

        return LectureCrew.build()

    @staticmethod
    def practice(
            lecturer_task,
    ):
        return PracticeCrew.build(
            lecturer_task
        )

    @staticmethod
    def profile():
        return ProfileCrew.build()