"""Seed data for testing - sample mentors."""

from .models import MentorProfile


SAMPLE_MENTORS = [
    MentorProfile(
        id="mentor-001",
        alias="mgarcia",
        name="Maria Garcia",
        email="mgarcia@microsoft.com",
        max_mentees=3,
        current_mentees=1,
        location="Redmond, WA",
        open_to_in_person=True,
        business_function="Software Engineering",
        education_level="Master's",
        team="Azure Core",
        current_work_summary="Building distributed caching services for Azure's global infrastructure.",
        hobbies=["Salsa dancing", "Hiking in the PNW", "Board games"],
        mentoring_areas=["Career Development", "Being Latino/Hispanic at Microsoft and the U.S.", "Networking"],
        erg_affiliation=["HOLA", "SOMOS"],
        interesting_fact="I moved from Mexico City to Seattle and have hiked every major trail in Washington state.",
    ),
    MentorProfile(
        id="mentor-002",
        alias="crodriguez",
        name="Carlos Rodriguez",
        email="crodriguez@microsoft.com",
        max_mentees=2,
        current_mentees=0,
        location="Mountain View, CA",
        open_to_in_person=True,
        business_function="Product Management",
        education_level="Bachelor's",
        team="Microsoft 365",
        current_work_summary="Leading product strategy for collaboration features in Microsoft Teams.",
        hobbies=["Soccer", "Cooking Colombian food", "Photography"],
        mentoring_areas=["Leadership", "Navigating conversations with managers", "Industry insights"],
        erg_affiliation=["HOLA"],
        interesting_fact="I'm a semi-professional photographer who has exhibited at two galleries in San Francisco.",
    ),
    MentorProfile(
        id="mentor-003",
        alias="amorales",
        name="Ana Morales",
        email="amorales@microsoft.com",
        max_mentees=3,
        current_mentees=1,
        location="Austin, TX",
        open_to_in_person=True,
        business_function="User Experience (UX)",
        education_level="Master's",
        team="Surface Design",
        current_work_summary="Designing inclusive and accessible hardware experiences for Surface devices.",
        hobbies=["Painting", "Yoga", "Volunteering at local art programs"],
        mentoring_areas=["Personal Growth and Well Being", "Getting involved with ERGs at Microsoft", "Career Development"],
        erg_affiliation=["HOLA", "SOMOS"],
        interesting_fact="I grew up in Puerto Rico and I teach free art classes to kids in my neighborhood on weekends.",
    ),
    MentorProfile(
        id="mentor-004",
        alias="jlopez",
        name="Jorge Lopez",
        email="jlopez@microsoft.com",
        max_mentees=2,
        current_mentees=1,
        location="New York, NY",
        open_to_in_person=False,
        business_function="Finance",
        education_level="PhD",
        team="Corporate Finance",
        current_work_summary="Developing financial models for strategic investment decisions across Microsoft.",
        hobbies=["Chess", "Podcast hosting", "Running marathons"],
        mentoring_areas=["Career Development", "Industry insights", "Help with relocation (e.g. tips, advice, previous experiences)"],
        erg_affiliation=["HOLA"],
        interesting_fact="I've run 12 marathons across 8 countries and host a podcast about Latino professionals in tech.",
    ),
    MentorProfile(
        id="mentor-005",
        alias="lsanchez",
        name="Lucia Sanchez",
        email="lsanchez@microsoft.com",
        max_mentees=3,
        current_mentees=0,
        location="Redmond, WA",
        open_to_in_person=True,
        business_function="Research",
        education_level="PhD",
        team="Microsoft Research",
        current_work_summary="Researching natural language understanding for low-resource languages including Spanish dialects.",
        hobbies=["Reading sci-fi novels", "Baking", "Playing guitar"],
        mentoring_areas=["Being Latino/Hispanic at Microsoft and the U.S.", "Networking", "Personal Growth and Well Being"],
        erg_affiliation=["SOMOS"],
        interesting_fact="I play guitar in a cumbia band that performs at local festivals in the Seattle area.",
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
    from .repository import CosmosRepository

    async def main():
        repo = CosmosRepository()
        await seed_mentors(repo)

    asyncio.run(main())
