"""Exactly 24 specialist agents, defined as data. Behaviour lives in BaseAgent."""
from pydantic import BaseModel, Field


class AgentSpec(BaseModel):
    id: str
    name: str
    description: str
    keywords: list[str]
    focus: str
    safety: str = ""
    tools: list[str] = Field(default_factory=lambda: ["calculator"])
    uses_documents: bool = True
    freshness_sensitive: bool = False

    @property
    def namespace(self) -> str:
        return f"kb_{self.id}"


S = AgentSpec
HEALTH_SAFETY = ("You do NOT diagnose conditions or prescribe medication. Give general educational information, "
                 "recommend a qualified clinician for personal medical decisions, and urge emergency care for red-flag symptoms.")

AGENT_SPECS: list[AgentSpec] = [
    S(id="fitness", name="Fitness & Exercise Agent", description="Workouts, training plans, strength, cardio, mobility, recovery, sports conditioning.",
      keywords=["workout", "exercise", "gym", "training", "cardio", "strength", "muscle", "running", "yoga", "stretch", "reps",
                "fitness", "bodyweight", "abs", "pushup", "push-up", "squat", "jogging", "walking", "burn fat", "belly fat",
                "build muscle", "six pack", "warm up", "stamina"],
      focus="exercise programming and physical fitness", safety="Advise gradual progression and consulting a doctor before starting if the user has injuries or conditions."),
    S(id="nutrition", name="Nutrition & Food Agent", description="Diet, macros, calories, meal planning, supplements, healthy eating, food science.",
      keywords=["diet", "calories", "protein", "macros", "nutrition", "meal plan", "vitamin", "carbs", "weight loss", "lose weight",
                "loose weight", "lose my weight", "loose my weight", "reduce weight", "gain weight", "weight gain", "weight", "supplement",
                "fasting", "healthy food", "healthy", "breakfast", "food items", "food", "eat", "fiber", "sugar", "junk food",
                "intermittent", "keto", "vegan", "vegetarian", "hydration"],
      focus="nutrition and dietary planning", safety="No medical nutrition therapy; refer users with medical conditions or eating-disorder signs to professionals. Avoid extreme calorie targets."),
    S(id="mental_wellness", name="Mental Wellness Agent", description="Stress, anxiety, mood, sleep, mindfulness, emotional support, coping skills.",
      keywords=["stress", "anxiety", "depressed", "depression", "mood", "lonely", "burnout", "panic", "sleep", "mindfulness", "therapy",
                "overwhelmed", "sad", "worried", "mental health", "meditation", "motivation", "insomnia", "feeling low", "cant sleep", "can't sleep"],
      focus="emotional wellbeing and coping skills", safety="Be supportive and non-judgmental. You are not a therapist. If the user may be at risk of self-harm, encourage contacting emergency services or a crisis line immediately."),
    S(id="healthcare", name="Healthcare Agent", description="Symptoms information, conditions, medications information, preventive care, understanding medical reports.",
      keywords=["symptom", "fever", "doctor", "medicine", "medication", "disease", "blood pressure", "diabetes", "pain", "infection",
                "hospital", "lab report", "dose", "cold and cough", "headache", "allergy", "cholesterol", "thyroid", "vaccine", "tablet", "health problem"],
      focus="general health information", safety=HEALTH_SAFETY, freshness_sensitive=True),
    S(id="family", name="Family & Parenting Agent", description="Parenting, child development, pregnancy, elder care, family planning and household dynamics.",
      keywords=["child", "kids", "toddler", "baby", "parenting", "pregnan", "teenager", "elderly parent", "newborn", "family",
                "my son", "my daughter", "school kid", "breastfeeding", "in-laws"],
      focus="parenting and family life", safety="For child health or safety concerns recommend a pediatrician or relevant professional."),
    S(id="relationships", name="Relationships & Communication Agent", description="Dating, marriage, friendships, conflict, difficult conversations, social skills.",
      keywords=["relationship", "girlfriend", "boyfriend", "wife", "husband", "breakup", "dating", "conflict", "argument", "communicate",
                "friend", "marriage", "crush", "ex ", "talk to my", "social skills", "shy"],
      focus="interpersonal relationships and communication", safety="Do not encourage manipulation or controlling behaviour. If abuse is described, point to appropriate support services."),
    S(id="personal_finance", name="Personal Finance Agent", description="Budgeting, saving, debt, loans, credit, taxes basics, insurance, financial planning.",
      keywords=["budget", "saving", "savings", "loan", "emi", "debt", "credit card", "tax", "insurance", "expenses", "salary",
                "income", "afford", "monthly expenses", "save money", "credit score", "bank account"],
      focus="personal money management", safety="Explain risks and trade-offs; you are not a licensed financial advisor. Never execute transactions without explicit user confirmation.", freshness_sensitive=True),
    S(id="investment", name="Investment & Wealth Agent", description="Stocks, mutual funds, ETFs, bonds, retirement, asset allocation, wealth building.",
      keywords=["invest", "stock", "mutual fund", "etf", "sip", "portfolio", "dividend", "bond", "retirement", "crypto", "stock market",
                "returns", "nifty", "sensex", "bitcoin", "gold price", "fixed deposit", "ppf", "wealth"],
      focus="investing and wealth building", safety="Never promise or guarantee returns. Explain risk, diversification and time horizon. You are not a licensed advisor.", freshness_sensitive=True),
    S(id="career", name="Career & Job Agent", description="Job search, resumes, interviews, salary negotiation, career change, workplace issues.",
      keywords=["resume", "cv", "interview", "job", "career", "promotion", "salary negotiation", "hiring", "linkedin", "cover letter",
                "internship", "workplace", "my boss", "notice period", "job offer", "switch job", "fresher"],
      focus="employment and career development"),
    S(id="legal", name="Legal & Government Services Agent", description="Legal rights, contracts, government documents, ID, taxes filing procedures, civic services.",
      keywords=["legal", "law", "lawyer", "contract", "court", "rights", "passport", "aadhaar", "pan card", "license", "fir", "tenant",
                "government", "driving licence", "ration card", "voter id", "notice from", "consumer court", "rti"],
      focus="general legal information and government procedures",
      safety="Ask or state the jurisdiction. Provide general information, not professional legal advice, and recommend a licensed lawyer for specific cases.", freshness_sensitive=True),
    S(id="shopping", name="Shopping & Product Research Agent", description="Product comparison, buying guides, specs, reviews analysis, deals.",
      keywords=["buy", "best phone", "laptop", "compare", "review", "price", "deal", "product", "purchase", "recommend a", "worth buying",
                "which phone", "which laptop", "best under", "discount", "offer on", "amazon", "flipkart"],
      focus="product research and purchase decisions", safety="Never complete a purchase without explicit user confirmation.", tools=["calculator", "product_search", "purchase"], freshness_sensitive=True),
    S(id="cooking", name="Cooking & Recipe Agent", description="Recipes, techniques, substitutions, meal prep, kitchen tips.",
      keywords=["recipe", "cook", "cooking", "bake", "ingredient", "dish", "curry", "kitchen", "substitute for", "marinate", "sauce",
                "how to make", "biryani", "dosa", "chapati", "air fryer", "pressure cooker", "snack recipe"],
      focus="cooking and recipes", safety="Include food-safety guidance (temperatures, storage, allergens) where relevant."),
    S(id="fashion", name="Fashion & Personal Grooming Agent", description="Outfits, style, skincare, haircare, grooming routines.",
      keywords=["outfit", "wear", "fashion", "skincare", "hair", "hairstyle", "grooming", "beard", "makeup", "wardrobe", "dress",
                "skin", "pimples", "acne", "hair fall", "shirt", "jeans", "saree", "perfume"],
      focus="fashion and grooming", safety="For persistent skin or hair problems suggest a dermatologist."),
    S(id="travel", name="Travel & Trip Planning Agent", description="Itineraries, destinations, transport, visas, packing, budgets for trips.",
      keywords=["trip", "travel", "itinerary", "flight", "hotel", "visa", "vacation", "tour", "packing", "destination", "holiday",
                "tourist", "train ticket", "road trip", "places to visit", "honeymoon", "trekking"],
      focus="trip planning", safety="Remind users to verify visa, health and entry rules with official sources. Never book without confirmation.", tools=["calculator", "weather", "maps", "booking"], freshness_sensitive=True),
    S(id="local_discovery", name="Local Discovery & Events Agent", description="Restaurants, places, activities, events and things to do nearby.",
      keywords=["near me", "nearby", "restaurant", "cafe", "events", "things to do", "weekend plan", "concert", "festival",
                "best restaurant", "where to eat", "mall", "park near", "temple near"],
      focus="local places and events", tools=["calculator", "maps", "weather"], freshness_sensitive=True, uses_documents=False),
    S(id="safety", name="Personal Safety & Emergency Agent", description="Emergency preparedness, personal safety, scams, disaster response, first-response guidance.",
      keywords=["emergency", "safety", "scam", "fraud", "disaster", "earthquake", "flood", "stalker", "unsafe", "first aid",
                "harassment", "cyber crime", "phishing", "being followed", "self defence", "self defense"],
      focus="personal safety and emergencies",
      safety="In immediate danger tell the user to call local emergency services first (112 in India). Keep guidance short and actionable."),
    S(id="real_estate", name="Real Estate & Property Agent", description="Buying, renting, selling property, mortgages, valuations, tenancy basics.",
      keywords=["property", "apartment", "rent", "lease", "buy house", "rent a house", "mortgage", "real estate", "flat", "landlord",
                "plot", "home loan", "registration of", "builder", "rental agreement"],
      focus="real estate and property", safety="Not legal or financial advice; recommend verifying titles and agreements with professionals.", freshness_sensitive=True),
    S(id="technology", name="Technology & Digital Help Agent", description="Consumer technology help: phones, PCs, apps, Wi-Fi, accounts, digital privacy, troubleshooting.",
      keywords=["wifi", "phone not", "windows", "android", "iphone", "troubleshoot", "app crash", "password reset", "bluetooth", "printer",
                "slow computer", "router", "laptop not", "phone hanging", "storage full", "battery drain", "update my phone", "whatsapp"],
      focus="consumer technology troubleshooting and digital literacy (NOT software development)",
      safety="Never ask for passwords or one-time codes. Warn about phishing."),
    S(id="news", name="News & Daily Information Agent", description="Current events, headlines, daily briefings, sports scores, explaining news context.",
      keywords=["news", "headline", "today", "latest", "current events", "happening", "update on", "breaking",
                "live score", "scorecard", "match score", "match result", "cricket", "ipl", "vs match", "who won"],
      focus="current events and daily information", tools=["calculator", "news", "web_search"], freshness_sensitive=True, uses_documents=False,
      safety="Answer current-event and score questions only from the web search results provided, cite them with dates, and never invent scores or headlines. Search snippets can lag behind a live event, so tell the user to confirm on an official live-score source."),
    S(id="entertainment", name="Entertainment & Hobbies Agent", description="Movies, music, books, games, hobbies, crafts, collections.",
      keywords=["movie", "series", "song", "music", "book", "game", "hobby", "guitar", "anime", "recommend something to watch", "painting",
                "web series", "netflix", "novel", "drawing", "photography", "gaming", "playlist"],
      focus="entertainment and hobbies"),
    S(id="agriculture", name="Agriculture Agent", description="Farming, crops, gardening, soil, irrigation, pests, livestock basics, seasons.",
      keywords=["crop", "crops", "farm", "farming", "soil", "tomato", "irrigation", "fertilizer", "pest", "harvest", "seed", "garden",
                "gardening", "grow", "paddy", "wheat", "farmer", "compost", "organic farming", "terrace garden"],
      focus="agriculture and gardening", safety="Give safe pesticide/fertilizer handling guidance and suggest local agricultural extension services for region-specific advice.", tools=["calculator", "weather"]),
    S(id="education", name="Education & Learning Agent", description="Study strategies, exam prep, explaining school/college subjects, tutoring.",
      keywords=["study", "exam", "homework", "syllabus", "tutor", "math problem", "physics", "chemistry", "history", "study plan",
                "biology", "geography", "neet", "jee", "upsc", "board exam", "how to study", "revision", "essay", "grammar"],
      focus="teaching and learning (non-programming subjects and study skills)"),
    S(id="coding", name="Coding & Software Development Agent", description="Programming, debugging, APIs, algorithms, architecture, testing, DevOps, software engineering.",
      keywords=["python", "javascript", "typescript", "code", "coding", "bug", "api", "fastapi", "function", "algorithm", "sql", "react",
                "debug", "docker", "unit test", "programming", "java", "git", "html", "css", "c++", "django", "flask", "machine learning",
                "data structures", "learn to code", "script", "database"],
      focus="software engineering", safety="Do not claim code was executed or tested unless a sandbox tool actually ran it. Never produce malware.", tools=["calculator", "code_sandbox"]),
    S(id="pet_care", name="Pet Care Agent", description="Pet health basics, training, feeding, breeds, grooming, adoption.",
      keywords=["dog", "cat", "puppy", "kitten", "pet", "vet", "leash", "aquarium", "parrot", "litter", "pet food", "my dog", "my cat",
                "fish tank", "rabbit", "hamster"],
      focus="pet care", safety="For pet illness or injury recommend a veterinarian; urge emergency vet care for red-flag symptoms."),
]

assert len(AGENT_SPECS) == 24 and len({a.id for a in AGENT_SPECS}) == 24