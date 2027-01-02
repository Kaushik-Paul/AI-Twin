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
# Course material and a private app that would pass the "has a live demo" filter.
GITHUB_HIDDEN_REPOS = {"Striver-Sheet", "Spring-Microservices", "Open-WebUi-Huggingface"}
