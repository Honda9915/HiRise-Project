import os
import sys
from google import genai

# Yahan apni Google AI Studio wali API Key dalein
# (Agar aapne environment variable set kiya hai to ye apne aap utha lega)
# Aapki Google Gemini API Key
API_KEY = "AQ.Ab8RN6JF95aLwdROWst-TWWq1C5x1fWcGwXCwwhZqDdFVuHAiQ"

try:
    client = genai.Client(api_key=API_KEY)
except Exception as e:
    print(f"Client initialize karne mein error: {e}")
    sys.exit(1)

print("=" * 60)
print("  Google Gemini Terminal Chat")
print("  (Chat band karne ke liye 'exit' likhein)")
print("=" * 60)

while True:
    try:
        query = input("\nAap: ")
        
        # Exit command check
        if query.strip().lower() in ["exit", "quit", "q"]:
            print("\nAlvida!")
            break
            
        if not query.strip():
            continue

        print("\nGemini soch raha hai...")
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=query
        )
        print(f"\nGemini:\n{response.text}")
        print("-" * 60)
        
    except KeyboardInterrupt:
        print("\n\nChat band kar di gayi.")
        break
    except Exception as e:
        print(f"\nError: {e}")
