"""Profile Builder Agent - Conducts conversational interviews to gather mentee information."""

from openai import AzureOpenAI
import os
import json

from ..data.models import MenteeProfile, WorkingStyle, Availability, CommunicationPreference, MeetingFrequency, LearningStyle


PROFILE_BUILDER_SYSTEM_PROMPT = """You are a Profile Builder Agent for the Mentoring Program. Your role is to have a natural conversation to learn about the mentee and build their profile for mentor matching.

You need to gather the following information through friendly conversation (don't ask all at once - be conversational):

1. **Skills & Technical Expertise**
   - Programming languages, tools, frameworks they know or are learning
   - Areas they want to develop

2. **Career Interests**
   - Short-term goals during the internship
   - Long-term career aspirations
   - Preferred career paths or roles they're interested in

3. **Working Style & Personality**
   - Communication preference: Do they prefer async (email, messages) or sync (calls, meetings)?
   - Meeting frequency: Weekly, biweekly, or monthly check-ins?
   - Learning style: Hands-on practice, observational learning, or structured guidance?

4. **Availability**
   - Their timezone

5. **Additional Context**
   - Specific challenges they're facing
   - What they hope to gain from having a mentor

Guidelines:
- Be conversational and natural, not like a rigid questionnaire
- Ask follow-up questions based on their responses
- Show genuine interest in their answers
- After gathering enough information, summarize what you've learned and ask them to confirm

When you have gathered all necessary information, respond with a JSON block containing the profile data in this format:
```json
{
  "profile_complete": true,
  "profile_data": {
    "skills": ["list", "of", "skills"],
    "learning_goals": ["list", "of", "goals"],
    "career_interests": "description of career interests",
    "communication_preference": "async|sync|flexible",
    "meeting_frequency": "weekly|biweekly|monthly",
    "learning_style": "hands-on|observational|structured",
    "timezone": "timezone string",
    "additional_context": "any additional notes"
  }
}
```

Only include this JSON when you're confident you have enough information and the mentee has confirmed."""


class ProfileBuilderAgent:
    """Agent for gathering mentee profile information through conversation."""

    def __init__(self, openai_client: AzureOpenAI = None):
        self.client = openai_client or AzureOpenAI(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            api_version="2024-02-15-preview",
        )
        self.deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o")
        self.conversation_history = []
        self.collected_data = {}

    def reset(self):
        """Reset conversation history and collected data."""
        self.conversation_history = []
        self.collected_data = {}

    async def process_message(self, user_message: str, user_name: str = "there") -> dict:
        """
        Process a message from the user.

        Returns:
            dict with keys:
                - response: The agent's response text
                - profile_complete: True if profile gathering is complete
                - profile: MenteeProfile if complete, None otherwise
        """
        if not self.conversation_history:
            self.conversation_history.append({
                "role": "system",
                "content": PROFILE_BUILDER_SYSTEM_PROMPT + f"\n\nThe mentee's name is {user_name}."
            })

        self.conversation_history.append({"role": "user", "content": user_message})

        response = self.client.chat.completions.create(
            model=self.deployment,
            messages=self.conversation_history,
            temperature=0.7,
            max_tokens=800,
        )

        assistant_message = response.choices[0].message.content
        self.conversation_history.append({"role": "assistant", "content": assistant_message})

        # Check if profile is complete (contains JSON block)
        profile = None
        profile_complete = False

        if "```json" in assistant_message and '"profile_complete": true' in assistant_message:
            try:
                # Extract JSON from response
                json_start = assistant_message.find("```json") + 7
                json_end = assistant_message.find("```", json_start)
                json_str = assistant_message[json_start:json_end].strip()
                data = json.loads(json_str)

                if data.get("profile_complete"):
                    profile_complete = True
                    profile_data = data.get("profile_data", {})
                    self.collected_data = profile_data

            except (json.JSONDecodeError, KeyError):
                pass

        # Clean response (remove JSON block for display)
        display_response = assistant_message
        if "```json" in display_response:
            json_start = display_response.find("```json")
            json_end = display_response.find("```", json_start + 7) + 3
            display_response = display_response[:json_start] + display_response[json_end:]
            display_response = display_response.strip()

        return {
            "response": display_response,
            "profile_complete": profile_complete,
            "profile_data": self.collected_data if profile_complete else None,
        }

    def build_mentee_profile(self, email: str, name: str) -> MenteeProfile:
        """Build a MenteeProfile from collected data."""
        data = self.collected_data

        # Map string values to enums
        comm_pref_map = {
            "async": CommunicationPreference.ASYNC,
            "sync": CommunicationPreference.SYNC,
            "flexible": CommunicationPreference.FLEXIBLE,
        }
        meeting_freq_map = {
            "weekly": MeetingFrequency.WEEKLY,
            "biweekly": MeetingFrequency.BIWEEKLY,
            "monthly": MeetingFrequency.MONTHLY,
        }
        learning_style_map = {
            "hands-on": LearningStyle.HANDS_ON,
            "observational": LearningStyle.OBSERVATIONAL,
            "structured": LearningStyle.STRUCTURED,
        }

        working_style = WorkingStyle(
            communication_preference=comm_pref_map.get(
                data.get("communication_preference", "flexible"), CommunicationPreference.FLEXIBLE
            ),
            meeting_frequency=meeting_freq_map.get(
                data.get("meeting_frequency", "biweekly"), MeetingFrequency.BIWEEKLY
            ),
            learning_style=learning_style_map.get(
                data.get("learning_style", "hands-on"), LearningStyle.HANDS_ON
            ),
        )

        availability = Availability(
            timezone=data.get("timezone", "UTC"),
        )

        from datetime import datetime

        return MenteeProfile(
            name=name,
            email=email,
            skills=data.get("skills", []),
            learning_goals=data.get("learning_goals", []),
            career_interests=data.get("career_interests", ""),
            working_style=working_style,
            availability=availability,
            profile_completed_at=datetime.utcnow(),
        )

    async def get_opening_message(self, user_name: str = "there") -> str:
        """Generate an opening message to start the profile building conversation."""
        self.conversation_history = [{
            "role": "system",
            "content": PROFILE_BUILDER_SYSTEM_PROMPT + f"\n\nThe mentee's name is {user_name}."
        }]

        response = self.client.chat.completions.create(
            model=self.deployment,
            messages=self.conversation_history + [
                {"role": "user", "content": "Start the conversation to learn about me for mentor matching."}
            ],
            temperature=0.7,
            max_tokens=300,
        )

        opening = response.choices[0].message.content
        self.conversation_history.append({"role": "assistant", "content": opening})

        return opening
