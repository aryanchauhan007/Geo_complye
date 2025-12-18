import os
import json
import logging
from anthropic import Anthropic
from dotenv import load_dotenv
from typing import Dict, List, Optional, Any
from paid import Paid

load_dotenv()

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
anthropic = Anthropic(api_key=ANTHROPIC_API_KEY)
DEFAULT_MODEL_STR = "claude-sonnet-4-20250514"

paid_client = Paid(token="743b645e-d1d0-44df-a0ed-0c4226217d40")
paid_client.initialize_tracing()

logger = logging.getLogger(__name__)

def generate_cohorts(
    brand_name: str,
    research_context: Dict,
    keywords: List[str],
    industry: Optional[str] = None,
    num_cohorts: int = 5
) -> List[Dict[str, Any]]:
    """
    Generate thematic cohorts (topics) for prompt organization.
    Similar to Peec AI's topic grouping system.
    
    Returns:
        List of cohort dictionaries with structure:
        {
            'name': 'Cohort Name',
            'description': 'What this cohort covers',
            'prompt_count': 5  # How many prompts to generate for this cohort
        }
    """
    if not ANTHROPIC_API_KEY:
        raise ValueError("Anthropic API key not found")
    
    try:
        # Extract context
        industry_text = industry or research_context.get('brand_category', 'market')
        competitors = research_context.get('competitors', [])[:5]
        competitors_str = ", ".join(competitors) if competitors else "market competitors"
        keywords_str = ", ".join(keywords[:10]) if keywords else ""
        custom_keywords_highlight = ""
        if keywords:
            custom_keywords_highlight = f"\n🎯 Priority Keywords: {', '.join(keywords[:5])}"
        # Build cohort generation prompt
        prompt = f"""You are a GEO (Generative Engine Optimization) strategist mapping the complete search ecosystem around brands. Your goal is to identify diverse stakeholder groups who search for information related to the brand, even if they never become customers.

BRAND CONTEXT:
Brand: {brand_name}
Industry: {industry_text}
Key Competitors: {competitors_str}
Category Keywords: {keywords_str}{custom_keywords_highlight}

TASK: Generate exactly {num_cohorts} distinct thematic cohorts (review topics) that represent different stakeholder groups in the brand's ecosystem.

COHORT DIVERSITY REQUIREMENTS:
You MUST ensure that you pick those categories that lies under the majority, like for any particular brand whichever stakeholder can search the most about that brand, use the brand context for analysing this. Select from these categories (DO NOT use all - pick the most relevant {num_cohorts}):

**DIRECT USERS & CUSTOMERS:**
Primary end-users actively using the product/service
Different user segments (beginners vs advanced, different age groups, use cases)
Power users vs casual users

**DECISION MAKERS & INFLUENCERS:**
Buyers/purchasers (if different from users)
Parents, guardians, family members making decisions
Consultants, advisors recommending solutions
Reviewers, critics, industry experts evaluating options

**PROFESSIONAL ECOSYSTEM:**
Industry professionals working in the space
Partners, suppliers, distributors, resellers
Service providers complementing the brand
Trainers, educators teaching about the domain

**INSTITUTIONAL STAKEHOLDERS:**
Organizations/institutions implementing at scale
Administrators, managers overseeing deployment
Procurement teams evaluating options
Policy makers, regulators, compliance officers

**CAREER & EMPLOYMENT:**
Job seekers interested in working with/for the brand
Students exploring career paths in the industry
Professionals seeking certifications or upskilling

**INVESTORS & ANALYSTS:**
Potential investors evaluating the company
Market researchers analyzing the industry
Business analysts studying competitive landscape
Franchisees or business partners assessing opportunities

**ADJACENT AUDIENCES:**
Competitors researching the brand
Journalists, media covering the industry
Academic researchers studying the sector
Technology/solution integrators

**INDIRECT BENEFICIARIES:**
People affected by the brand's impact (community, environment)
Advocacy groups monitoring the industry
General public interested in industry trends

COHORT QUALITY CRITERIA:
1. **No overlap** - Each cohort must represent a genuinely different perspective
2. **Specific personas** - Avoid generic names like "Users" or "Customers"; be specific (e.g., "First-time Home Buyers" not "Buyers")
3. **Searchable intent** - Each cohort should represent people who actually search for information
4. **Relevant to brand** - Must have a logical connection to {brand_name}'s business
5. **Varying proximity** - Mix of close stakeholders (direct users) and distant stakeholders (industry observers)
6. **Different journey stages** - Discovery, evaluation, usage, advocacy, troubleshooting
7. generate according to a hierarchy from the largest stakeholders first and then other below that, accordingly

FORBIDDEN PATTERNS:
✗ Generic cohorts: "Customers", "Users", "People"
✗ Overlapping cohorts: "Product Features" and "Product Capabilities"
✗ Multiple cohorts for same audience: "Students" and "Learners"
✗ Too narrow: "Left-handed iOS developers in Mumbai"
✗ Non-searchable: "Silent observers who never search"

OUTPUT FORMAT:
Return a JSON array with exactly {num_cohorts} cohort objects. Each object must have:
"name": Specific cohort name (3-6 words, descriptive of the persona/context)
"description": One detailed sentence explaining WHO these people are and WHAT they search for
"prompt_count": Integer (5) - always use 3 prompts per cohort

Example structure:
[
  {{
    "name": "Exam Preparation Strategies",
    "description": "Students and parents seeking effective study methods, revision techniques, and test-taking strategies for Cambridge examinations",
    "prompt_count": 5
  }},
  {{
    "name": "Curriculum Adoption Decisions",
    "description": "School administrators and curriculum coordinators evaluating whether to implement international education frameworks and comparing different examination boards",
    "prompt_count": 5
  }},
  ...
]

VALIDATION CHECKLIST BEFORE RETURNING:
[ ] All {num_cohorts} cohorts represent different stakeholder groups?
[ ] No generic names like "Users", "Customers", "People"?
[ ] Each cohort has a clear, specific persona?
[ ] Cohorts cover both direct and indirect stakeholders?
[ ] No overlapping search intents between cohorts?
[ ] Mix of different proximity levels to the brand?
[ ] All descriptions explain WHO and WHAT they search for?

Now generate exactly {num_cohorts} diverse, non-overlapping cohorts for {brand_name} in the {industry_text} industry.

Return ONLY the JSON array, no other text."""

        # Call Claude
        response = paid_client.trace(
        external_customer_id="brand-analysis-customer",
        external_agent_id="cohort-generator-agent",
        fn=lambda: anthropic.messages.create(
            model=DEFAULT_MODEL_STR,
            max_tokens=1500,
            temperature=0.7,
            messages=[{"role": "user", "content": prompt}]
        )
    )
        
        response_text = response.content[0].text.strip()
        
        # Extract JSON from response
        cohorts = extract_json_from_response(response_text)
        
        if not cohorts or len(cohorts) == 0:
            logger.warning("No cohorts extracted, using fallback")
            return get_fallback_cohorts(industry_text, num_cohorts)
        
        # Validate structure
        validated_cohorts = []
        for cohort in cohorts[:num_cohorts]:
            if isinstance(cohort, dict) and 'name' in cohort and 'description' in cohort:
                validated_cohorts.append({
                    'name': str(cohort['name']),
                    'description': str(cohort.get('description', '')),
                    'prompt_count': int(cohort.get('prompt_count', 3))
                })
        
        logger.info(f"✅ Generated {len(validated_cohorts)} cohorts for {brand_name}")
        for c in validated_cohorts:
            logger.info(f"  📁 {c['name']}: {c['prompt_count']} prompts")
        
        return validated_cohorts
        
    except Exception as e:
        logger.error(f"Error generating cohorts: {str(e)}")
        return get_fallback_cohorts(industry or 'product', num_cohorts)


def extract_json_from_response(text: str) -> List[Dict]:
    """Extract JSON array from Claude response"""
    import re
    
    # Try to find JSON array
    json_match = re.search(r'\[[\s\S]*\]', text)
    if json_match:
        try:
            return json.loads(json_match.group(0))
        except json.JSONDecodeError:
            pass
    
    # Try parsing entire response
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return []


def get_fallback_cohorts(industry: str, num_cohorts: int = 5) -> List[Dict]:
    """Fallback cohorts if LLM generation fails"""
    fallback = [
        {
            'name': f'Top {industry.title()} Brands',
            'description': f'Users searching for leading brands and rankings in {industry}',
            'prompt_count': 4
        },
        {
            'name': 'Product Comparison',
            'description': f'Users comparing different {industry} options and alternatives',
            'prompt_count': 3
        },
        {
            'name': 'Reviews & Reputation',
            'description': f'Users researching reviews and brand reputation in {industry}',
            'prompt_count': 3
        },
        {
            'name': 'Buying Guide',
            'description': f'Users seeking advice on how to choose {industry} products',
            'prompt_count': 3
        },
        {
            'name': 'Industry Trends',
            'description': f'Users interested in latest trends and innovations in {industry}',
            'prompt_count': 2
        }
    ]
    
    return fallback[:num_cohorts]
