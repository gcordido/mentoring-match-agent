"""Seed data for testing - sample mentors."""

from ..data.models import (
    MentorProfile,
    WorkingStyle,
    Availability,
    CommunicationPreference,
    MeetingFrequency,
    LearningStyle,
)


SAMPLE_MENTORS = [
    MentorProfile(
        id="mentor-001",
        name="Sarah Chen",
        email="sarah.chen@company.com",
        title="Senior Software Engineer",
        department="Cloud Platform",
        skills=["Python", "Azure", "Kubernetes", "Go", "System Design"],
        career_path="Backend Engineering → Cloud Architecture",
        years_experience=8,
        working_style=WorkingStyle(
            communication_preference=CommunicationPreference.FLEXIBLE,
            meeting_frequency=MeetingFrequency.BIWEEKLY,
            learning_style=LearningStyle.HANDS_ON,
        ),
        availability=Availability(timezone="America/Los_Angeles", hours_per_month=8),
        current_mentees=1,
        max_mentees=3,
        bio="Passionate about distributed systems and helping new engineers grow. I love pair programming and believe in learning by doing.",
    ),
    MentorProfile(
        id="mentor-002",
        name="Marcus Johnson",
        email="marcus.johnson@company.com",
        title="Principal PM",
        department="AI Products",
        skills=["Product Strategy", "AI/ML", "User Research", "Data Analysis", "Agile"],
        career_path="Engineering → Product Management → Leadership",
        years_experience=12,
        working_style=WorkingStyle(
            communication_preference=CommunicationPreference.ASYNC,
            meeting_frequency=MeetingFrequency.WEEKLY,
            learning_style=LearningStyle.STRUCTURED,
        ),
        availability=Availability(timezone="America/New_York", hours_per_month=6),
        current_mentees=2,
        max_mentees=3,
        bio="Former engineer turned PM. I enjoy helping people navigate career transitions and understand the business side of technology.",
    ),
    MentorProfile(
        id="mentor-003",
        name="Priya Sharma",
        email="priya.sharma@company.com",
        title="Staff Engineer",
        department="Machine Learning",
        skills=["Python", "TensorFlow", "PyTorch", "MLOps", "Data Science"],
        career_path="Data Science → ML Engineering → Staff Engineer",
        years_experience=10,
        working_style=WorkingStyle(
            communication_preference=CommunicationPreference.SYNC,
            meeting_frequency=MeetingFrequency.WEEKLY,
            learning_style=LearningStyle.OBSERVATIONAL,
        ),
        availability=Availability(timezone="America/Los_Angeles", hours_per_month=10),
        current_mentees=0,
        max_mentees=2,
        bio="ML enthusiast with a focus on practical applications. I believe in showing rather than telling - let's work on real problems together.",
    ),
    MentorProfile(
        id="mentor-004",
        name="James Wilson",
        email="james.wilson@company.com",
        title="Engineering Manager",
        department="Developer Tools",
        skills=["TypeScript", "React", "Node.js", "Team Leadership", "Technical Writing"],
        career_path="Frontend → Full Stack → Engineering Management",
        years_experience=9,
        working_style=WorkingStyle(
            communication_preference=CommunicationPreference.FLEXIBLE,
            meeting_frequency=MeetingFrequency.BIWEEKLY,
            learning_style=LearningStyle.STRUCTURED,
        ),
        availability=Availability(timezone="Europe/London", hours_per_month=8),
        current_mentees=1,
        max_mentees=2,
        bio="I've made the transition from IC to management and love helping others figure out their path, whether that's technical or managerial.",
    ),
    MentorProfile(
        id="mentor-005",
        name="Elena Rodriguez",
        email="elena.rodriguez@company.com",
        title="Senior UX Designer",
        department="Design Systems",
        skills=["UX Design", "Figma", "User Research", "Design Systems", "Accessibility"],
        career_path="Graphic Design → UX Design → Design Systems",
        years_experience=7,
        working_style=WorkingStyle(
            communication_preference=CommunicationPreference.SYNC,
            meeting_frequency=MeetingFrequency.WEEKLY,
            learning_style=LearningStyle.HANDS_ON,
        ),
        availability=Availability(timezone="America/Chicago", hours_per_month=6),
        current_mentees=1,
        max_mentees=3,
        bio="Design advocate focused on creating inclusive experiences. I love collaborative design sessions and helping people develop their design thinking.",
    ),
]


async def seed_mentors(repository) -> list[MentorProfile]:
    """Seed the database with sample mentors."""
    created = []
    for mentor in SAMPLE_MENTORS:
        try:
            await repository.create_mentor(mentor)
            created.append(mentor)
            print(f"Created mentor: {mentor.name}")
        except Exception as e:
            print(f"Error creating mentor {mentor.name}: {e}")
    return created


if __name__ == "__main__":
    import asyncio
    from ..data.repository import CosmosRepository

    async def main():
        repo = CosmosRepository()
        await seed_mentors(repo)

    asyncio.run(main())
