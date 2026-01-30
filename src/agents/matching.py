"""Matching Agent - Finds the best mentor match for a mentee."""

from openai import AzureOpenAI
import os
import json

from ..data.models import MentorProfile, MenteeProfile, Match


MATCHING_SYSTEM_PROMPT = """You are a Matching Agent for the Mentoring Program. Your role is to analyze a mentee's profile and find the best mentor match from available mentors.

You will receive:
1. A mentee profile with their skills, goals, working style, and preferences
2. A list of available mentors with their profiles

Your task:
1. Analyze the compatibility between the mentee and each mentor
2. Score each potential match based on these weighted factors:
   - Skills Alignment (30%): Technical skills overlap and complementary expertise
   - Career Interest Fit (25%): Mentor's experience aligns with mentee's goals
   - Personality Compatibility (25%): Working style and communication preferences
   - Availability Match (15%): Timezone and schedule compatibility
   - Mentor Capacity (5%): Current mentee load vs max capacity

3. Return your analysis as JSON in this format:
```json
{
  "best_match": {
    "mentor_id": "uuid of best matching mentor",
    "confidence_score": 0.85,
    "explanation": "Detailed explanation of why this mentor is the best match"
  },
  "analysis": [
    {
      "mentor_id": "uuid",
      "mentor_name": "name",
      "scores": {
        "skills_alignment": 0.8,
        "career_fit": 0.9,
        "personality_compatibility": 0.7,
        "availability_match": 0.8,
        "capacity_factor": 1.0
      },
      "total_score": 0.82,
      "notes": "Brief notes on this match"
    }
  ]
}
```

Be thorough in your analysis and provide clear explanations."""


class MatchingAgent:
    """Agent for finding the best mentor match for a mentee."""

    def __init__(self, openai_client: AzureOpenAI = None):
        self.client = openai_client or AzureOpenAI(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            api_version="2024-02-15-preview",
        )
        self.deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o")

    async def find_match(
        self, mentee: MenteeProfile, available_mentors: list[MentorProfile]
    ) -> dict:
        """
        Find the best mentor match for a mentee.

        Args:
            mentee: The mentee's profile
            available_mentors: List of available mentor profiles

        Returns:
            dict with keys:
                - match: Match object if found, None otherwise
                - explanation: Human-readable explanation
                - all_scores: Detailed scoring for all mentors
        """
        if not available_mentors:
            return {
                "match": None,
                "explanation": "No mentors are currently available. Please try again later.",
                "all_scores": [],
            }

        # Prepare mentee profile for the prompt
        mentee_info = {
            "name": mentee.name,
            "skills": mentee.skills,
            "learning_goals": mentee.learning_goals,
            "career_interests": mentee.career_interests,
            "working_style": {
                "communication_preference": mentee.working_style.communication_preference.value,
                "meeting_frequency": mentee.working_style.meeting_frequency.value,
                "learning_style": mentee.working_style.learning_style.value,
            },
            "timezone": mentee.availability.timezone,
        }

        # Prepare mentor profiles for the prompt
        mentors_info = []
        for mentor in available_mentors:
            mentors_info.append({
                "id": mentor.id,
                "name": mentor.name,
                "title": mentor.title,
                "department": mentor.department,
                "skills": mentor.skills,
                "career_path": mentor.career_path,
                "years_experience": mentor.years_experience,
                "working_style": {
                    "communication_preference": mentor.working_style.communication_preference.value,
                    "meeting_frequency": mentor.working_style.meeting_frequency.value,
                    "teaching_style": mentor.working_style.learning_style.value,
                },
                "timezone": mentor.availability.timezone,
                "hours_per_month": mentor.availability.hours_per_month,
                "current_mentees": mentor.current_mentees,
                "max_mentees": mentor.max_mentees,
                "bio": mentor.bio,
            })

        # Build the prompt
        prompt = f"""Analyze and find the best mentor match.

MENTEE PROFILE:
{json.dumps(mentee_info, indent=2)}

AVAILABLE MENTORS:
{json.dumps(mentors_info, indent=2)}

Provide your analysis and recommendation as JSON."""

        response = self.client.chat.completions.create(
            model=self.deployment,
            messages=[
                {"role": "system", "content": MATCHING_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,  # Lower temperature for more consistent matching
            max_tokens=2000,
        )

        result_text = response.choices[0].message.content

        # Parse the JSON response
        try:
            # Extract JSON from response
            if "```json" in result_text:
                json_start = result_text.find("```json") + 7
                json_end = result_text.find("```", json_start)
                json_str = result_text[json_start:json_end].strip()
            else:
                json_str = result_text

            result = json.loads(json_str)
            best_match_data = result.get("best_match", {})

            if best_match_data and best_match_data.get("mentor_id"):
                match = Match(
                    mentee_id=mentee.id,
                    mentor_id=best_match_data["mentor_id"],
                    confidence_score=best_match_data.get("confidence_score", 0.0),
                    match_explanation=best_match_data.get("explanation", ""),
                )

                return {
                    "match": match,
                    "explanation": best_match_data.get("explanation", ""),
                    "all_scores": result.get("analysis", []),
                }

        except (json.JSONDecodeError, KeyError) as e:
            return {
                "match": None,
                "explanation": f"Error processing match results: {str(e)}",
                "all_scores": [],
            }

        return {
            "match": None,
            "explanation": "Could not determine a suitable match.",
            "all_scores": [],
        }

    async def generate_introduction_message(
        self, mentee: MenteeProfile, mentor: MentorProfile, match: Match
    ) -> str:
        """Generate a personalized introduction message for the mentor and mentee."""
        prompt = f"""Generate a warm, professional introduction message to send to both the mentor and mentee about their match.

MENTEE: {mentee.name}
- Skills: {', '.join(mentee.skills)}
- Goals: {', '.join(mentee.learning_goals)}
- Interests: {mentee.career_interests}

MENTOR: {mentor.name}
- Title: {mentor.title}
- Department: {mentor.department}
- Skills: {', '.join(mentor.skills)}
- Bio: {mentor.bio}

MATCH EXPLANATION: {match.match_explanation}

Create a message that:
1. Introduces them to each other
2. Highlights why they were matched
3. Suggests next steps for connecting
4. Is warm and encouraging

Keep it concise but personal."""

        response = self.client.chat.completions.create(
            model=self.deployment,
            messages=[
                {"role": "system", "content": "You are a helpful assistant creating introduction messages for a mentoring program."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            max_tokens=500,
        )

        return response.choices[0].message.content
