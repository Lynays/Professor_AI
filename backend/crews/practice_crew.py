"""Assessment phases run independently across the student's submission boundary."""
from backend.crews.interaction_crew import InteractionCrew


class PracticeCrew:
    @staticmethod
    def generate():
        return InteractionCrew.generate()

    @staticmethod
    def evaluate():
        return InteractionCrew.evaluate()
