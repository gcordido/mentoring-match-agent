"""Intake Agent - Greets mentees and initiates the profiling process."""

from openai import AzureOpenAI
import os


INTAKE_SYSTEM_PROMPT = """You are a friendly Intake Agent for the Mentoring Program. Your role is to:

1. Warmly welcome the mentee to the program
2. Briefly explain what the mentoring program offers
3. Explain that you'll be gathering some information to find them the best mentor match
4. Confirm they consent to having their information stored for matching purposes

Keep your responses concise and friendly. Once they consent, indicate that you're ready to hand off to the Profile Builder to learn more about them.

If they have questions about the program, answer them helpfully. Key program details:
- Mentors are experienced professionals in the company
- Matching is based on skills, career interests, and working style compatibility
- Mentorship typically involves regular check-ins (frequency depends on both parties)
- The program is designed to support intern growth and integration

Always be encouraging and make the mentee feel welcome."""


class IntakeAgent:
    """Agent for welcoming mentees and collecting consent."""

    def __init__(self, openai_client: AzureOpenAI = None):
        self.client = openai_client or AzureOpenAI(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            api_version="2024-02-15-preview",
        )
        self.deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o")
        self.conversation_history = []

    def reset(self):
        """Reset conversation history."""
        self.conversation_history = []

    async def process_message(self, user_message: str, user_name: str = "there") -> dict:
        """
        Process a message from the user.

        Returns:
            dict with keys:
                - response: The agent's response text
                - consent_given: True if user consented to data collection
                - ready_for_handoff: True if ready to transfer to Profile Builder
        """
        # Add welcome context on first message
        if not self.conversation_history:
            self.conversation_history.append({
                "role": "system",
                "content": INTAKE_SYSTEM_PROMPT + f"\n\nThe mentee's name is {user_name}."
            })

        self.conversation_history.append({"role": "user", "content": user_message})

        response = self.client.chat.completions.create(
            model=self.deployment,
            messages=self.conversation_history,
            temperature=0.7,
            max_tokens=500,
        )

        assistant_message = response.choices[0].message.content
        self.conversation_history.append({"role": "assistant", "content": assistant_message})

        # Check for consent indicators
        consent_keywords = ["yes", "agree", "consent", "sure", "okay", "ok", "sounds good", "i'm in", "let's do it"]
        user_lower = user_message.lower()
        consent_given = any(keyword in user_lower for keyword in consent_keywords)

        # Ready for handoff if consent is given
        ready_for_handoff = consent_given and len(self.conversation_history) >= 4

        return {
            "response": assistant_message,
            "consent_given": consent_given,
            "ready_for_handoff": ready_for_handoff,
        }

    async def get_welcome_message(self, user_name: str = "there") -> str:
        """Generate an initial welcome message."""
        self.conversation_history = [{
            "role": "system",
            "content": INTAKE_SYSTEM_PROMPT + f"\n\nThe mentee's name is {user_name}. Generate a warm welcome message."
        }]

        response = self.client.chat.completions.create(
            model=self.deployment,
            messages=self.conversation_history + [
                {"role": "user", "content": "Generate a welcome message for me."}
            ],
            temperature=0.7,
            max_tokens=300,
        )

        welcome = response.choices[0].message.content
        self.conversation_history.append({"role": "assistant", "content": welcome})

        return welcome
