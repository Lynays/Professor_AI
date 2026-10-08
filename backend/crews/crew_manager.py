"""Lazy imports avoid loading AI tooling during API startup."""
class CrewManager:
    @staticmethod
    def lecture(task_callback=None):
        from backend.crews.lecture_crew import LectureCrew
        return LectureCrew.build(task_callback=task_callback)

    @staticmethod
    def qa():
        from backend.crews.interaction_crew import InteractionCrew
        return InteractionCrew.qa()

    @staticmethod
    def practice():
        from backend.crews.practice_crew import PracticeCrew
        return PracticeCrew.generate()

    @staticmethod
    def evaluate():
        from backend.crews.practice_crew import PracticeCrew
        return PracticeCrew.evaluate()

    @staticmethod
    def profile():
        from backend.crews.profile_crew import ProfileCrew
        return ProfileCrew.build()
