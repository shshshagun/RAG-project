"""Fixed replies in each language the assistant speaks. These never come from the model."""

LANGUAGES = ("English", "Hindi", "Hinglish")

HELP = {
    "English": "I can help with this store only: policies, products, orders, payments and "
    "refunds. What would you like to know?",
    "Hindi": "मैं केवल इस स्टोर के बारे में मदद कर सकता हूँ: नियम, प्रोडक्ट, ऑर्डर, पेमेंट और रिफंड। "
    "आप क्या जानना चाहेंगे?",
    "Hinglish": "Main sirf is store ke baare mein help kar sakta hoon: policies, products, "
    "orders, payments aur refunds. Aap kya jaanna chahenge?",
}

SIGN_IN = {
    "English": "Please sign in first, so I can find your orders.",
    "Hindi": "कृपया पहले साइन इन करें, ताकि मैं आपके ऑर्डर ढूँढ सकूँ।",
    "Hinglish": "Please pehle sign in karein, taaki main aapke orders dhoondh sakoon.",
}

UNKNOWN = {
    "English": "I don't know. I couldn't find that in the store's documents, "
    "so please contact our support team.",
    "Hindi": "मुझे यह नहीं पता। यह जानकारी स्टोर के दस्तावेज़ों में नहीं मिली, "
    "इसलिए कृपया हमारी सपोर्ट टीम से संपर्क करें।",
    "Hinglish": "Mujhe yeh nahi pata. Yeh jaankari store ke documents mein nahi mili, "
    "isliye please hamari support team se contact karein.",
}
