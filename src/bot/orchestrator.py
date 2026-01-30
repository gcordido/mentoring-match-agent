"""Multi-agent orchestrator for the mentoring match bot."""

from enum import Enum
from typing import Optional
from dataclasses import dataclass, field

from ..agents import IntakeAgent, ProfileBuilderAgent, MatchingAgent
from ..data.models import MenteeProfile, MentorProfile, Match
from ..data.repository import CosmosRepository


class ConversationState(str, Enum):
    """States in the conversation flow."""

    WELCOME = "welcome"
    INTAKE = "intake"
    PROFILE_BUILDING = "profile_building"
    MATCHING = "matching"
    COMPLETE = "complete"


@dataclass
class UserSession:
    """Tracks user session state."""

    user_id: str
    user_name: str
    user_email: str
    state: ConversationState = ConversationState.WELCOME
    consent_given: bool = False
    profile_complete: bool = False
    mentee_profile: Optional[MenteeProfile] = None
    match: Optional[Match] = None
    matched_mentor: Optional[MentorProfile] = None


class Orchestrator:
    """
    Orchestrates the multi-agent conversation flow.

    Flow:
    1. WELCOME -> Intake Agent sends welcome message
    2. INTAKE -> Intake Agent collects consent
    3. PROFILE_BUILDING -> Profile Builder Agent gathers information
    4. MATCHING -> Matching Agent finds best mentor
    5. COMPLETE -> Results delivered
    """

    def __init__(self, repository: CosmosRepository = None):
        self.intake_agent = IntakeAgent()
        self.profile_builder = ProfileBuilderAgent()
        self.matching_agent = MatchingAgent()
        self.repository = repository
        self.sessions: dict[str, UserSession] = {}

    def get_or_create_session(
        self, user_id: str, user_name: str, user_email: str
    ) -> UserSession:
        """Get existing session or create a new one."""
        if user_id not in self.sessions:
            self.sessions[user_id] = UserSession(
                user_id=user_id,
                user_name=user_name,
                user_email=user_email,
            )
        return self.sessions[user_id]

    async def process_message(
        self, user_id: str, user_name: str, user_email: str, message: str
    ) -> str:
        """
        Process an incoming message and return the response.

        This method routes messages to the appropriate agent based on
        the current conversation state.
        """
        session = self.get_or_create_session(user_id, user_name, user_email)

        # Handle based on current state
        if session.state == ConversationState.WELCOME:
            return await self._handle_welcome(session)

        elif session.state == ConversationState.INTAKE:
            return await self._handle_intake(session, message)

        elif session.state == ConversationState.PROFILE_BUILDING:
            return await self._handle_profile_building(session, message)

        elif session.state == ConversationState.MATCHING:
            return await self._handle_matching(session)

        elif session.state == ConversationState.COMPLETE:
            return self._handle_complete(session)

        return "I'm sorry, something went wrong. Please try again."

    async def _handle_welcome(self, session: UserSession) -> str:
        """Handle the welcome state - send initial greeting."""
        welcome_message = await self.intake_agent.get_welcome_message(session.user_name)
        session.state = ConversationState.INTAKE
        return welcome_message

    async def _handle_intake(self, session: UserSession, message: str) -> str:
        """Handle the intake state - collect consent."""
        result = await self.intake_agent.process_message(message, session.user_name)

        if result["ready_for_handoff"]:
            session.consent_given = True
            session.state = ConversationState.PROFILE_BUILDING

            # Reset profile builder and get opening
            self.profile_builder.reset()
            opening = await self.profile_builder.get_opening_message(session.user_name)

            return f"{result['response']}\n\n---\n\n{opening}"

        return result["response"]

    async def _handle_profile_building(self, session: UserSession, message: str) -> str:
        """Handle the profile building state - gather mentee information."""
        result = await self.profile_builder.process_message(message, session.user_name)

        if result["profile_complete"]:
            # Build the mentee profile
            session.mentee_profile = self.profile_builder.build_mentee_profile(
                email=session.user_email,
                name=session.user_name,
            )
            session.profile_complete = True
            session.state = ConversationState.MATCHING

            # Save to database if repository is available
            if self.repository:
                await self.repository.create_mentee(session.mentee_profile)

            # Proceed to matching
            matching_response = await self._handle_matching(session)
            return f"{result['response']}\n\n---\n\n{matching_response}"

        return result["response"]

    async def _handle_matching(self, session: UserSession) -> str:
        """Handle the matching state - find best mentor."""
        if not session.mentee_profile:
            return "Error: Profile not found. Please start over."

        # Get available mentors
        if self.repository:
            available_mentors = await self.repository.get_available_mentors()
        else:
            # For testing without database
            available_mentors = []

        if not available_mentors:
            session.state = ConversationState.COMPLETE
            return (
                "🔍 I've analyzed your profile and I'm ready to find your match!\n\n"
                "However, there are currently no mentors available in our system. "
                "A program administrator will be notified and will reach out to you "
                "once a mentor becomes available.\n\n"
                "Thank you for your patience!"
            )

        # Find the best match
        result = await self.matching_agent.find_match(
            mentee=session.mentee_profile,
            available_mentors=available_mentors,
        )

        if result["match"]:
            session.match = result["match"]

            # Get mentor details
            if self.repository:
                session.matched_mentor = await self.repository.get_mentor(
                    result["match"].mentor_id
                )

                # Save the match
                await self.repository.create_match(result["match"])

                # Update mentee with matched mentor
                session.mentee_profile.matched_mentor_id = result["match"].mentor_id
                await self.repository.update_mentee(session.mentee_profile)

                # Update mentor's current mentee count
                if session.matched_mentor:
                    session.matched_mentor.current_mentees += 1
                    await self.repository.update_mentor(session.matched_mentor)

            session.state = ConversationState.COMPLETE

            # Generate introduction message
            if session.matched_mentor:
                intro = await self.matching_agent.generate_introduction_message(
                    mentee=session.mentee_profile,
                    mentor=session.matched_mentor,
                    match=result["match"],
                )

                return (
                    f"🎉 **Great news! I've found your mentor match!**\n\n"
                    f"**Your Mentor:** {session.matched_mentor.name}\n"
                    f"**Title:** {session.matched_mentor.title}\n"
                    f"**Department:** {session.matched_mentor.department}\n\n"
                    f"**Why this match?**\n{result['explanation']}\n\n"
                    f"**Match Confidence:** {result['match'].confidence_score:.0%}\n\n"
                    f"---\n\n{intro}"
                )

        session.state = ConversationState.COMPLETE
        return (
            "I wasn't able to find a suitable match at this time. "
            "A program administrator will review your profile and "
            "help find the right mentor for you."
        )

    def _handle_complete(self, session: UserSession) -> str:
        """Handle the complete state - conversation is finished."""
        if session.matched_mentor:
            return (
                f"You've already been matched with {session.matched_mentor.name}! "
                "If you have questions about the mentoring program, please contact "
                "the program administrator."
            )
        return (
            "Your profile has been submitted. A program administrator will "
            "be in touch with you soon regarding your mentor match."
        )

    def reset_session(self, user_id: str):
        """Reset a user's session to start over."""
        if user_id in self.sessions:
            del self.sessions[user_id]
        self.intake_agent.reset()
        self.profile_builder.reset()
