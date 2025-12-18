# import requests
# import json
# import sys

# # Your SerpAPI Key
# API_KEY = "dd008ea2d258b6d6d6b9f79c548ed36f540227cfde9f81261dac83bc8be7a759"

# def fetch_ai_overview(query):
#     print(f"--- Searching for: '{query}' ---")
    
#     # 1. Initial Search Request
#     base_url = "https://serpapi.com/search"
#     params = {
#         "engine": "google",
#         "q": query,
#         "api_key": API_KEY,
#         "hl": "en",  # English
#         "gl": "us"   # AI Overviews are most stable in US results
#     }

#     try:
#         response = requests.get(base_url, params=params)
#         data = response.json()
        
#         # Check if the search itself failed
#         if "error" in data:
#             print(f"Error: {data['error']}")
#             return

#         # 2. Check for AI Overview in the response
#         if "ai_overview" not in data:
#             print("No AI Overview found for this query.")
#             # Sometimes Google doesn't trigger it for every query.
#             return

#         ai_data = data["ai_overview"]

#         # 3. Handle 'page_token' (Asynchronous AI Overview)
#         # If the overview isn't ready, SerpAPI gives a token to fetch it separately.
#         if "page_token" in ai_data:
#             print("AI Overview is generating... fetching full content...")
#             token_params = {
#                 "engine": "google_ai_overview",
#                 "page_token": ai_data["page_token"],
#                 "api_key": API_KEY
#             }
#             token_response = requests.get(base_url, params=token_params)
#             token_data = token_response.json()
            
#             if "ai_overview" in token_data:
#                 ai_data = token_data["ai_overview"]
#             else:
#                 print("Failed to retrieve full AI Overview via token.")
#                 return

#         # 4. Parse and Display Results
#         print("\n=== GOOGLE AI OVERVIEW RESPONSE ===")
        
#         # Helper list to store references for easy lookup
#         references = ai_data.get("references", [])
        
#         # Print Text Blocks
#         if "text_blocks" in ai_data:
#             for block in ai_data["text_blocks"]:
#                 # Print the text snippet
#                 if "snippet" in block:
#                     text = block["snippet"]
#                     print(f"\n{text}")
#                 elif "list" in block:
#                     for item in block["list"]:
#                         print(f"• {item.get('snippet', '')}")

#                 # Print inline citations for this specific block if available
#                 if "reference_indexes" in block:
#                     citations = block["reference_indexes"]
#                     citation_links = []
#                     for index in citations:
#                         if index < len(references):
#                             ref = references[index]
#                             citation_links.append(f"[{index+1}] {ref.get('source', 'Source')}")
#                     if citation_links:
#                         print(f"   (Sources: {', '.join(citation_links)})")

#         # 5. Print Full Citations/References List
#         print("\n=== CITATIONS / REFERENCES ===")
#         if references:
#             for i, ref in enumerate(references):
#                 title = ref.get("title", "No Title")
#                 link = ref.get("link", "No Link")
#                 source = ref.get("source", "Unknown Source")
#                 print(f"[{i+1}] {source}: {title}")
#                 print(f"    {link}")
#         else:
#             print("No citations provided.")

#     except Exception as e:
#         print(f"An error occurred: {e}")

# # Main execution
# if __name__ == "__main__":
#     # You can change the prompt here to test different inputs
#     user_prompt = input("Enter your prompt (or press Enter for default 'how to optimize for GEO'): ")
#     if not user_prompt:
#         user_prompt = "how to optimize for GEO"
    
#     fetch_ai_overview(user_prompt)



#=================Search api======================

import requests
import json
import time

# Your SearchAPI.io Key
API_KEY = "FZZ2NwT7wQUb6fZeyy4Hbof2"
BASE_URL = "https://www.searchapi.io/api/v1/search"

def get_complete_ai_overview(query):
    print(f"--- 1. Initiating Search for: '{query}' ---")
    
    # Step 1: Standard Search to get Page Token
    initial_params = {
        "engine": "google",
        "q": query,
        "api_key": API_KEY,
        "location": "India",
        "gl": "us",
        "hl": "en"
    }

    try:
        response = requests.get(BASE_URL, params=initial_params)
        data = response.json()
        ai_overview = data.get("ai_overview", {})

        if not ai_overview:
            print("Result: No AI Overview triggered for this query.")
            return

        # Check if we need to fetch via token (Async) or if we have data (Sync)
        if "page_token" in ai_overview:
            page_token = ai_overview["page_token"]
            print("--- 2. Token found. Fetching full content... ---")
            fetch_full_content(page_token)
        elif "text_blocks" in ai_overview:
            print("--- 2. Content returned immediately. ---")
            parse_and_display_all(ai_overview)
        else:
            print("AI Overview detected but no readable content found.")

    except Exception as e:
        print(f"Error in Step 1: {e}")

def fetch_full_content(page_token):
    # Step 2: Fetching the actual AI data
    params = {
        "engine": "google_ai_overview",
        "api_key": API_KEY,
        "page_token": page_token
    }

    try:
        response = requests.get(BASE_URL, params=params)
        data = response.json()
        
        # SearchAPI sometimes wraps the result, sometimes returns it direct
        if "text_blocks" in data:
            parse_and_display_all(data)
        elif "ai_overview" in data:
            parse_and_display_all(data["ai_overview"])
        else:
            print("Received data but could not find 'text_blocks' or 'ai_overview' key.")
            # Debug: print keys to see what we actually got
            print(f"Available keys: {list(data.keys())}")

    except Exception as e:
        print(f"Error in Step 2: {e}")

def parse_and_display_all(ai_data):
    """
    Extracts citations, inline links, and related searches.
    """
    print("\n" + "="*50)
    print("       COMPLETE GOOGLE AI OVERVIEW REPORT")
    print("="*50)

    # --- 1. THE GENERATED TEXT ---
    print("\n[AI RESPONSE TEXT]")
    if "markdown" in ai_data:
        print(ai_data["markdown"])
    elif "text_blocks" in ai_data:
        for block in ai_data["text_blocks"]:
            if "snippet" in block: print(block["snippet"])
            if "answer" in block: print(block["answer"])

    # --- 2. MAIN SOURCE CITATIONS ---
    # These are the numbered sources usually at the bottom or top
    refs = ai_data.get("reference_links", ai_data.get("references", []))
    
    print(f"\n[SOURCE CITATIONS] (Count: {len(refs)})")
    if refs:
        for i, ref in enumerate(refs):
            title = ref.get("title", "No Title")
            source = ref.get("source", "Unknown Source")
            link = ref.get("link", "No Link")
            print(f"  {i}. {source}: {title}")
            print(f"     -> {link}")
    else:
        print("  No source citations provided in 'reference_links'.")

    # --- 3. INLINE / CONTEXT LINKS ---
    # These are links attached to specific words in the text (e.g. "Ronaldo")
    # They are NOT sources, but they are links in the overview.
    print("\n[INLINE & ENTITY LINKS]")
    found_inline = False
    if "text_blocks" in ai_data:
        for block in ai_data["text_blocks"]:
            # Check for direct link on the block
            if "link" in block:
                found_inline = True
                txt = block.get("answer", block.get("snippet", "Link Block"))
                print(f"  • Entity: {txt[:50]}...")
                print(f"    -> {block['link']}")
            
            # Check for related searches inside the block
            if "related_searches" in block:
                for rs in block["related_searches"]:
                    found_inline = True
                    print(f"  • Related Topic: {rs.get('query', 'Topic')}")
                    print(f"    -> {rs.get('link', '')}")

    if not found_inline:
        print("  No inline entity links found.")

    print("\n" + "="*50)

# Main Execution
if __name__ == "__main__":
    while True:
        query = input("\nEnter prompt (or 'q' to quit): ")
        if query.lower() in ['q', 'quit']:
            break
        get_complete_ai_overview(query)