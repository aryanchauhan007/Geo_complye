import os
import asyncio
from typing import List, Dict, Any, Optional
import json

from dotenv import load_dotenv
load_dotenv()
# LLM imports
from anthropic import Anthropic
from openai import OpenAI
import google.genai as genai
import re

# Import Google AI Overview scraper
from services.google_ai_overview_scraper import extract_ai_overview_links, setup_driver

# API Keys
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
PERPLEXITY_API_KEY = os.environ.get("PERPLEXITY_API_KEY")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

# Initialize clients
anthropic_client = Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None
openai_client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
gemini_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

def detect_available_llms() -> List[str]:
    """Dynamically detect which LLM APIs are available based on API keys"""
    available = []
   
    if ANTHROPIC_API_KEY:
        available.append("Claude")
    if OPENAI_API_KEY:
        available.append("ChatGPT")
    if PERPLEXITY_API_KEY:
        available.append("Perplexity")
    if GEMINI_API_KEY:
        available.append("Google AI")
        available.append("Gemini")  # ✅ ADD: Support both naming conventions
    
    # Google AI Overview doesn't need API key - uses Selenium
    # Always available as it doesn't require API credentials
    available.append("Google AI Overview")
    
    return available

async def execute_claude(prompt: str) -> Dict[str, Any]:
    """Execute prompt using Claude with web search enabled"""
    try:
        # ✅ NEW: Enhanced system prompt that enforces citations section
        claude_system_prompt = """You are a knowledgeable market researcher. Provide detailed, factual responses about brands, products, and market information. Include specific examples and citations when possible.
            

RESPONSE FORMAT (CRITICAL - follow exactly):
1. Provide a detailed, factual response with specific examples and insights.
2. At the end of your response, add a "Citations:" section with real URLs you reference.
3. Format citations as:

Citations:
- Source Title: https://example.com
- Another Source: https://another.com

CITATION RULES:
- Only include URLs you actually reference or mention in your answer
- Do NOT include made-up or fictitious URLs
- If you mention a specific website, brand, or article, include its real URL if you know it
- If unsure of the exact URL, omit it rather than guessing
- Aim for 2-5 citations if possible
- Each line should start with a dash (-) followed by title and URL"""

        response = anthropic_client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2000,
            temperature=0.3,
            system=claude_system_prompt,
            messages=[{"role": "user", "content": prompt}]
        )
        
        parts = []
        for block in response.content:
            # SDK block object
            if getattr(block, "type", None) == "text":
                parts.append(block.text)
            # Just in case it's a plain dict
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))

        response_text = "\n".join(parts).strip()
        
        # ✅ NEW: Use structured citation extraction
        citation_data = extract_citations_from_claude(response_text)
        
        # Use cleaned answer text (without Citations section) as response
        clean_response = citation_data['answer_text'] if citation_data['has_citations_section'] else response_text
        
        return {
            'llm_name': 'Claude',
            'response': clean_response,
            'citations': citation_data['citations'],
            'success': True,
            'error': None
        }
    except Exception as e:
        return {
            'llm_name': 'Claude',
            'response': '',
            'citations': [],
            'success': False,
            'error': str(e)
        }

async def execute_chatgpt(prompt: str) -> Dict[str, Any]:
    """Execute prompt using ChatGPT (GPT-4o)"""
    try:
        response = openai_client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "You are a knowledgeable market researcher. Provide detailed, factual responses about brands, products, and market information."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=2000
        )
        
        response_text = response.choices[0].message.content
        citations = extract_urls_from_text(response_text)
        
        return {
            'llm_name': 'ChatGPT',
            'response': response_text,
            'citations': citations,
            'success': True,
            'error': None
        }
    except Exception as e:
        return {
            'llm_name': 'ChatGPT',
            'response': '',
            'citations': [],
            'success': False,
            'error': str(e)
        }

async def execute_perplexity(prompt: str) -> Dict[str, Any]:
    """Execute prompt using Perplexity with online search"""
    try:
        import httpx
        
        headers = {
            'Authorization': f'Bearer {PERPLEXITY_API_KEY}',
            'Content-Type': 'application/json'
        }
        
        data = {
            "model": "llama-3.1-sonar-large-128k-online",
            "messages": [
                {
                    "role": "system",
                    "content": "You are a knowledgeable market researcher. Provide detailed, factual responses with citations."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "temperature": 0.2,
            "top_p": 0.9,
            "stream": False
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                'https://api.perplexity.ai/chat/completions',
                headers=headers,
                json=data,
                timeout=60.0
            )
            response.raise_for_status()
            result = response.json()
        
        response_text = result['choices'][0]['message']['content']
        citations = result.get('citations', [])
        
        return {
            'llm_name': 'Perplexity',
            'response': response_text,
            'citations': citations,
            'success': True,
            'error': None
        }
    except Exception as e:
        return {
            'llm_name': 'Perplexity',
            'response': '',
            'citations': [],
            'success': False,
            'error': str(e)
        }

async def execute_google_ai(prompt: str) -> Dict[str, Any]:
    """Execute prompt using Google Gemini"""
    try:
        response = gemini_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt
        )
        
        response_text = response.text or ""
        citations = extract_urls_from_text(response_text)
        
        return {
            'llm_name': 'Google AI',
            'response': response_text,
            'citations': citations,
            'success': True,
            'error': None
        }
    except Exception as e:
        return {
            'llm_name': 'Google AI',
            'response': '',
            'citations': [],
            'success': False,
            'error': str(e)
        }

def extract_urls_from_text(text: str) -> List[str]:
    """Extract URLs from text using regex"""
    import re
    url_pattern = r'https?://[^\s<>"{}|\\^`\[\]]+'
    urls = re.findall(url_pattern, text)
    return list(set(urls))

def extract_citations_from_claude(text: str) -> Dict[str, Any]:
    """
    ✅ NEW FUNCTION: Extract citations from Claude's structured response.
    
    Claude formats citations as:
    Citations:
    - Title: URL
    - Title: URL
    
    Returns dict with:
    - citations: List of URLs
    - answer_text: Response text without citations section
    - has_citations_section: Boolean indicating if Citations section was found
    """
    
    citations = []
    answer_text = text
    has_citations_section = False
    
    # Find the Citations section
    citations_pattern = r'Citations?:\s*\n((?:[-•*]\s*.+\n?)+)'
    match = re.search(citations_pattern, text, re.IGNORECASE)
    
    if match:
        has_citations_section = True
        citations_block = match.group(1)
        answer_text = text[:match.start()].strip()  # Everything before Citations section
        
        # Extract URLs from the citations block
        # Pattern: "- Title: URL" or "- URL"
        url_pattern = r'https?://[^\s\n<>"\)}\]]+|www\.[^\s\n<>"\)}\]]+\.[^\s\n<>"\)}\]]*'
        urls = re.findall(url_pattern, citations_block)
        
        for url in urls:
            # Normalize URLs
            if not url.startswith('http'):
                url = 'https://' + url
            if url not in citations:
                citations.append(url)
    else:
        # Fallback: just extract any URLs from the whole text
        urls = extract_urls_from_text(text)
        citations = urls if urls else []
        answer_text = text
    
    return {
        'citations': citations,
        'answer_text': answer_text,
        'has_citations_section': has_citations_section
    }



async def execute_prompt_on_llm(prompt: str, llm_name: str) -> Dict[str, Any]:
    """Execute a single prompt on a specific LLM"""
    if llm_name == "Claude":
        return await execute_claude(prompt)
    elif llm_name == "ChatGPT":
        return await execute_chatgpt(prompt)
    elif llm_name == "Perplexity":
        return await execute_perplexity(prompt)
    elif llm_name == "Google AI":
        return await execute_google_ai(prompt)
    elif llm_name == "Google AI Overview":
        # This should not be called in async context
        # Will be handled separately in sync function
        return {
            'llm_name': 'Google AI Overview',
            'response': 'Handled separately',
            'citations': [],
            'success': True,
            'error': None
        }
    else:
        return {
            'llm_name': llm_name,
            'response': '',
            'citations': [],
            'success': False,
            'error': f"Unknown LLM: {llm_name}"
        }

async def execute_prompts_multi_llm(prompts: List[str], llms: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """
    Execute multiple prompts across multiple LLMs concurrently
    
    Args:
        prompts: List of prompts to execute
        llms: Optional list of specific LLMs to use (if None, uses all available)
    
    Returns:
        List of results with structure:
        {
            'prompt': str,
            'prompt_index': int,
            'llm_name': str,
            'response': str,
            'citations': List[str],
            'success': bool,
            'error': Optional[str]
        }
    """
    if llms is None:
        llms = detect_available_llms()
    
    # Filter out Google AI Overview from async execution
    async_llms = [llm for llm in llms if llm != "Google AI Overview"]
    
    if not async_llms:
        return []
    
    # Create tasks for all prompt-LLM combinations
    tasks = []
    for prompt_index, prompt in enumerate(prompts):
        for llm_name in async_llms:
            tasks.append({
                'prompt': prompt,
                'prompt_index': prompt_index,
                'llm_name': llm_name
            })
    
    # Execute all tasks concurrently
    async_tasks = [
        execute_prompt_on_llm(task['prompt'], task['llm_name'])
        for task in tasks
    ]
    
    results = await asyncio.gather(*async_tasks, return_exceptions=True)
    
    # Combine results with prompt info
    final_results = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            final_results.append({
                'prompt': tasks[i]['prompt'],
                'prompt_index': tasks[i]['prompt_index'],
                'llm_name': tasks[i]['llm_name'],
                'response': '',
                'citations': [],
                'success': False,
                'error': str(result)
            })
        else:
            final_results.append({
                'prompt': tasks[i]['prompt'],
                'prompt_index': tasks[i]['prompt_index'],
            })
    
    return final_results

def execute_prompts_multi_llm_sync(prompts: List[str], llms: Optional[List[str]] = None, brand_name: str = None) -> List[Dict[str, Any]]:
    """
    Synchronous wrapper - FIXED VERSION with Gemini Rate Limit Handling
    """
    print(f"\n🚀 Executing {len(prompts)} prompts with {llms}")
    
    all_responses = []
    
    # ✅ NORMALIZE LLM NAMES: Handle "Gemini" as "Google AI"
    normalized_llms = []
    for llm in llms:
        llm_lower = llm.lower()
        if llm_lower in ["gemini", "google ai"]:
            normalized_llms.append("Google AI")
        elif llm_lower == "google ai overview":
            normalized_llms.append("Google AI Overview")
        elif llm_lower == "claude":
            normalized_llms.append("Claude")
        elif llm_lower == "mistral":
            normalized_llms.append("Mistral")
        elif llm_lower == "chatgpt":
            normalized_llms.append("ChatGPT")
        else:
            normalized_llms.append(llm)
    
    # Remove duplicates while preserving order
    normalized_llms = list(dict.fromkeys(normalized_llms))
    print(f"📋 Normalized LLMs: {normalized_llms}")
    
    # Check if Google AI Overview is in the list
    has_google_ai_overview = "Google AI Overview" in normalized_llms
    
    # Handle Google AI Overview separately (Selenium-based)
    if has_google_ai_overview:
        print("\n📊 Processing Google AI Overview (Selenium scraping)...")
        try:
            driver = setup_driver()
            print("  ✅ Chrome driver initialized")
            
            for prompt_index, prompt in enumerate(prompts):
                try:
                    print(f"\n  [{prompt_index + 1}/{len(prompts)}] Scraping: {prompt[:60]}...")
                    
                    # Extract AI Overview data
                    extraction_result = extract_ai_overview_links(driver, prompt, max_links=10)
                    
                    # Format response similar to other LLMs
                    answer_text = extraction_result.get('answer_text', '')
                    links = extraction_result.get('links', [])
                    
                    # Build response text with citations
                    response_text = answer_text
                    if links:
                        response_text += "\n\nSources:\n"
                        for link in links[:5]:  # Top 5 citations
                            response_text += f"- {link['title']}: {link['url']}\n"
                    
                    all_responses.append({
                        "prompt_index": prompt_index,
                        "prompt": prompt,
                        "llm_name": "Google AI Overview",
                        "response": response_text or "[No AI Overview found]",
                        "citations": [link['url'] for link in links]
                    })
                    
                    print(f"  ✅ Google AI Overview extracted ({len(answer_text)} chars, {len(links)} links)")
                    
                    # Delay between requests
                    if prompt_index < len(prompts) - 1:
                        import time
                        import random
                        delay = random.uniform(3, 5)
                        print(f"  ⏳ Waiting {delay:.1f}s...")
                        time.sleep(delay)
                        
                except Exception as e:
                    print(f"  ❌ Error with Google AI Overview: {str(e)}")
                    all_responses.append({
                        "prompt_index": prompt_index,
                        "prompt": prompt,
                        "llm_name": "Google AI Overview",
                        "response": f"[Error] {str(e)}",
                        "error": True
                    })
            
            driver.quit()
            print("\n  ✓ Browser closed")
            
        except Exception as e:
            print(f"\n  ❌ Failed to initialize Google AI Overview: {str(e)}")
    
    # Handle other LLMs (Claude, Mistral, Google AI/Gemini)
    other_llms = [llm for llm in normalized_llms if llm != "Google AI Overview"]
    
    for prompt_index, prompt in enumerate(prompts):
        for llm_name in other_llms:
            try:
                if llm_name == "Claude":
                    # ✅ UPDATED: Execute Claude synchronously with structured citation prompt
                    claude_system_prompt = """You are a knowledgeable market researcher analyzing brands and products.

RESPONSE FORMAT (CRITICAL - follow exactly):
1. Provide a detailed, factual response with specific examples and insights.
2. At the end of your response, add a "Citations:" section with real URLs you reference.
3. Format citations as:

Citations:
- Source Title: https://example.com
- Another Source: https://another.com

CITATION RULES:
- Only include URLs you actually reference or mention in your answer
- Do NOT include made-up or fictitious URLs
- If you mention a specific website, brand, or article, include its real URL if you know it
- If unsure of the exact URL, omit it rather than guessing
- Aim for 2-5 citations if possible
- Each line should start with a dash (-) followed by title and URL"""
                    
                    # Execute Claude synchronously
                    response = anthropic_client.messages.create(
                        model="claude-sonnet-4-20250514",
                        max_tokens=1000,
                        system=claude_system_prompt,
                        messages=[{"role": "user", "content": prompt}]
                    )
                    parts = []
                    for block in response.content:
                        if getattr(block, "type", None) == "text":
                            parts.append(block.text)
                        elif isinstance(block, dict) and block.get("type") == "text":
                            parts.append(block.get("text", ""))

                    response_text = "\n".join(parts).strip()
                    
                    # ✅ NEW: Extract citations from structured format
                    citation_data = extract_citations_from_claude(response_text)
                    clean_response = citation_data['answer_text'] if citation_data['has_citations_section'] else response_text

                    all_responses.append({
                        "prompt_index": prompt_index,
                        "prompt": prompt,
                        "llm_name": "Claude",
                        "response": clean_response,
                        "citations": citation_data['citations'],
                    })
                    print(f"  ✅ Claude executed")
                    
                elif llm_name == "Mistral":
                    import time
                    from mistralai import Mistral
                    
                    api_key = os.environ.get("MISTRAL_API_KEY")
                    if not api_key:
                        raise ValueError("MISTRAL_API_KEY is missing")

                    mistral_client = Mistral(api_key=api_key)
                    
                    # ✅ ADDED: Retry logic for network stability
                    max_retries = 3
                    response_text = ""
                    
                    for attempt in range(max_retries):
                        try:
                            message = mistral_client.chat.complete(
                                model="mistral-small-latest",
                                messages=[{"role": "user", "content": prompt}],
                                max_tokens=1000
                            )
                            response_text = message.choices[0].message.content
                            print(f"  ✅ Mistral executed")
                            break # Success! Exit retry loop
                            
                        except Exception as e:
                            if ("getaddrinfo" in str(e) or "11001" in str(e)) and attempt < max_retries - 1:
                                wait_time = 2 * (attempt + 1)
                                print(f"    ⚠️ Network glitch (attempt {attempt+1}/{max_retries}). Retrying in {wait_time}s...")
                                time.sleep(wait_time)
                            else:
                                raise e 

                    all_responses.append({
                        "prompt_index": prompt_index,
                        "prompt": prompt,
                        "llm_name": "Mistral",
                        "response": response_text,
                    })
                
                elif llm_name == "Google AI":
                    # ✅ FIXED: Added Rate Limit Retry Logic for Gemini
                    if not gemini_client:
                        raise ValueError("GEMINI_API_KEY is missing")
                    
                    import time
                    max_retries = 3
                    response_text = ""
                    citations = []
                    success = False
                    
                    for attempt in range(max_retries):
                        try:
                            response = gemini_client.models.generate_content(
                                model="gemini-2.0-flash-exp",
                                contents=prompt
                            )
                            
                            response_text = response.text or ""
                            citations = extract_urls_from_text(response_text)
                            success = True
                            print(f"  ✅ Gemini executed")
                            break
                            
                        except Exception as e:
                            # Check for 429 Rate Limit error
                            error_str = str(e)
                            if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str:
                                if attempt < max_retries - 1:
                                    wait_time = 65  # Wait slightly longer than the requested ~54s
                                    print(f"    ⏳ Gemini Rate Limit Hit (attempt {attempt+1}/{max_retries}). Waiting {wait_time}s...")
                                    time.sleep(wait_time)
                                else:
                                    print(f"    ❌ Gemini Rate Limit Persisted after {max_retries} retries.")
                                    raise e
                            else:
                                raise e

                    if success:
                        all_responses.append({
                            "prompt_index": prompt_index,
                            "prompt": prompt,
                            "llm_name": "Gemini",
                            "response": response_text,
                            "citations": citations,
                        })
                    
                else:
                    print(f"  ⚠️ Unknown LLM: {llm_name}")
                    
            except Exception as e:
                print(f"  ❌ Error with {llm_name}: {str(e)}")
                all_responses.append({
                    "prompt_index": prompt_index,
                    "prompt": prompt,
                    "llm_name": llm_name,
                    "response": f"[Error] {str(e)}",
                    "error": True
                })
    
    print(f"\n✅ Done! {len(all_responses)} responses\n")
    return all_responses