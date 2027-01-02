RESUME_URL = "https://storage.googleapis.com/kaushik-resources/Kaushik%20Paul%20Resume.pdf"
RESUME_CACHE_TTL_SECONDS = 3600
RESUME_FETCH_TIMEOUT_SECONDS = 10.0

MAILJET_SEND_URL = "https://api.mailjet.com/v3.1/send"
MAILJET_TIMEOUT_SECONDS = 10.0

# Cal.com or Calendly link. While empty, call requests are passed on by email instead.
BOOKING_URL = ""

PROJECTS_PAGE_URL = "https://projects.kaushikpaul.co.in/"
GITHUB_REPOS_URL = "https://api.github.com/users/Kaushik-Paul/repos?per_page=100&sort=pushed"
GITHUB_CACHE_TTL_SECONDS = 3600
GITHUB_TIMEOUT_SECONDS = 5.0
# Keep in step with the projects on PROJECTS_PAGE_URL. HF Drive is left out because its demo is paused.
GITHUB_PROJECT_REPOS = {
    "AI-Agentic-Coder",
    "AI-Twin",
    "Auto-AI-Agents-Creator",
    "Career-Conversation",
    "Cyber-Security-Agent",
    "Dlp-Video-Downloader",
    "Healthcare-Saas",
    "Manga-Colorization",
    "Manga-Translator-OCR",
    "Media-Toolbox",
    "Price-Is-Right",
    "Stock-Market-Portfolio-Manager",
    "Stock-Picker",
    "alex-agent",
    "janitorai-voice-studio",
}
