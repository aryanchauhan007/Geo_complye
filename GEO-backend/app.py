from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
import logging
import json
from dotenv import load_dotenv
import os
from supabase import create_client, Client
# Import your existing modules
from services.deep_research import conduct_deep_research
from services.prompt_generator import generate_prompts
from services.keyword_extractor import extract_keywords
from services.multi_llm_executor import execute_prompts_multi_llm_sync
from services.scoring_engine import calculate_scores, aggregate_results
from services.share_of_voice import calculate_share_of_voice
from services.database_manager import (
    create_session_id, save_session, save_llm_response, 
    save_scoring_result, save_competitors, save_share_of_voice,
    get_session_results, get_all_sessions, init_database, create_prompt_id, get_recent_sessions,
    get_saved_prompts, save_prompts_to_db, save_brand_score_summary  
)
from services.database_manager import (
    get_all_unique_brands,
    get_recent_sessions_by_brand,
    get_saved_prompts_for_analysis,
    get_visibility_history_for_same_prompts,
    get_product_specific_visibility_history
)
# Setup
load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
# Initialize Supabase client
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")
if not SUPABASE_URL or not SUPABASE_KEY:
    logger.warning(" SUPABASE_URL or SUPABASE_KEY not set - database operations may fail")
else:
    supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    logger.info(" Supabase client initialized")
# Initialize database
init_database()
# FastAPI app
app = FastAPI(
    title="Brand Visibility Analyzer API",
    description="Backend API for brand visibility analysis",
    version="1.0.0"
)
# ============= CORS MIDDLEWARE =============
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Store analysis progress
analysis_progress = {}
# ============= REQUEST MODELS =============
class AnalysisRequest(BaseModel):
    brand_name: str
    product_name: Optional[str] = None
    industry: Optional[str] = None
    website_url: Optional[str] = None
    selected_llms: List[str] = []
    regenerate_prompts: bool = True
    custom_keywords: Optional[List[str]] = None
    custom_competitors: Optional[List[str]] = None

# ============= API ENDPOINTS =============
@app.get("/health")
def health_check():
    """Check if API is running"""
    return {
        "status": "healthy",
        "message": "API is running!",
        "database": "Supabase"
    }

# In app.py - Update the /api/analysis/run endpoint

@app.post("/api/analysis/run")
async def run_analysis(request: AnalysisRequest, background_tasks: BackgroundTasks):
    """Start a new analysis (runs in background)"""
    try:
        # Validate request
        if not request.brand_name or not request.brand_name.strip():
            raise HTTPException(status_code=400, detail="Brand name is required")
        
        custom_keywords = None
        if request.custom_keywords and len(request.custom_keywords) > 0:
            # Clean and validate keywords
            custom_keywords = [k.strip() for k in request.custom_keywords if k.strip()]
            custom_keywords = list(set(custom_keywords))  # Remove duplicates
            if len(custom_keywords) > 20:
                custom_keywords = custom_keywords[:20]
            
            logger.info(f"✅ Custom keywords provided: {custom_keywords}")
        
        # Validate custom competitors if provided
        custom_competitors = None
        if request.custom_competitors and len(request.custom_competitors) > 0:
            # Clean and validate competitor names
            custom_competitors = [c.strip() for c in request.custom_competitors if c.strip()]
            
            # Remove duplicates
            custom_competitors = list(set(custom_competitors))
            
            # Limit to 10 competitors
            if len(custom_competitors) > 10:
                custom_competitors = custom_competitors[:10]
            
            logger.info(f"✅ Custom competitors provided: {custom_competitors}")
        
        # ✅ NEW: Use selected_llms if provided, otherwise empty list (will be selected in cohort selector)
        normalized_llms = []
        if request.selected_llms and len(request.selected_llms) > 0:
            valid_llms = ["Claude", "Mistral", "Google AI Overview"]
            
            for llm in request.selected_llms:
                if isinstance(llm, str):
                    matched = False
                    for valid_llm in valid_llms:
                        if valid_llm.lower() in llm.lower() or llm.lower() in valid_llm.lower():
                            normalized_llms.append(valid_llm)
                            matched = True
                            break
                    
                    if not matched and llm.lower() not in ["string", ""]:
                        normalized_llms.append(llm)
        
        # Create session ID
        session_id = create_session_id(request.brand_name, request.product_name)
        
        # Initialize progress tracking
        analysis_progress[session_id] = {
            "progress": 0,
            "current_step": "Initializing...",
            "status": "running",
            "session_id": session_id
        }
        
        logger.info(f"🚀 Analysis started for {request.brand_name} (Session: {session_id})")
        if normalized_llms:
            logger.info(f"   LLMs: {normalized_llms}")
        else:
            logger.info(f"   LLMs: Will be selected in cohort selector")
        if custom_competitors:
            logger.info(f"   Custom Competitors: {custom_competitors}")
        
        # Add background task
        background_tasks.add_task(
            execute_analysis_workflow,
            session_id,
            request.brand_name,
            request.product_name,
            request.industry,
            request.website_url,
            normalized_llms,  # Can be empty list now
            request.regenerate_prompts,
            custom_keywords,
            custom_competitors
        )
        
        return {
            "session_id": session_id,
            "status": "started",
            "message": f"Analysis started for {request.brand_name}"
        }
    
    except HTTPException as e:
        logger.error(f"❌ Validation error: {str(e.detail)}")
        raise
    except Exception as e:
        logger.error(f"❌ Error starting analysis: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    
@app.get("/api/recent-analyses")
def recent_analyses():
    try:
        # Adjust limit as needed (10 latest)
        recent_sessions = get_recent_sessions(limit=10)  
        # Example format: [{session_id, brand_name, timestamp, product_name, website_url}]
        return {"total": len(recent_sessions), "analyses": recent_sessions}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching recent analyses: {str(e)}")
    
@app.get("/api/analysis/status/{session_id}")
def get_status(session_id: str):
    """Get current analysis progress"""
    if session_id not in analysis_progress:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
    
    return analysis_progress[session_id]


@app.get("/api/results/{session_id}")
def get_results(session_id: str):
    """Get completed analysis results"""
    try:
        from services.database_manager import get_session_results_aggregated
        
        results = get_session_results_aggregated(session_id)
        if not results:
            raise HTTPException(status_code=404, detail="Session not found")
        return results
    except Exception as e:
        logger.error(f"Error fetching results: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
@app.get("/api/results/")
def list_sessions():
    """List all sessions"""
    try:
        sessions = get_all_sessions()
        return {
            "total": len(sessions),
            "sessions": sessions
        }
    except Exception as e:
        logger.error(f"Error listing sessions: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
@app.post("/api/analysis/generate-custom-cohort-prompts/{session_id}")
async def generate_custom_cohort_prompts(
    session_id: str,
    request: dict
):
    """
    Generate prompts for a user-created custom cohort.
    User provides cohort name/description, backend generates 5 prompts.
    """
    try:
        if session_id not in analysis_progress:
            raise HTTPException(status_code=404, detail="Session not found")
        
        cohort_name = request.get("cohort_name", "").strip()
        cohort_description = request.get("cohort_description", "").strip()
        
        if not cohort_name:
            raise HTTPException(status_code=400, detail="Cohort name is required")
        
        logger.info(f" Generating prompts for custom cohort: {cohort_name}")
        
        # Get session data for context
        from services.database_manager import get_session_results, get_cohorts_for_session, save_custom_cohort, save_prompts_with_cohorts
        
        session_data = get_session_results(session_id)
        if not session_data or 'session' not in session_data:
            raise HTTPException(status_code=404, detail="Session data not found")
        
        session_metadata = session_data['session']
        brand_name = session_metadata.get('brand_name')  #  Correct
        research_data = session_metadata.get('research_data', {})  #  Correct
        keywords = session_metadata.get('keywords', [])  #  Correct
        industry = session_metadata.get('industry')  #  Correct   
        
        # Create cohort dict for prompt generation
        custom_cohort = {
            'name': cohort_name,
            'description': cohort_description or f"Custom cohort focusing on {cohort_name}",
            'prompt_count': 5
        }
        
        # Generate prompts using existing logic
        from services.prompt_generator import generate_prompts_by_cohort
        
        prompts = generate_prompts_by_cohort(
            brand_name=brand_name,
            cohort=custom_cohort,
            research_context=research_data,
            keywords=keywords,
            industry=industry
        )
        
        # Save custom cohort to database
        existing_cohorts = get_cohorts_for_session(session_id)
        cohort_order = len(existing_cohorts)
        
        cohort_id = save_custom_cohort(
            session_id,
            cohort_name,
            cohort_description or custom_cohort['description'],
            cohort_order
        )
        
        if cohort_id < 0:
            raise HTTPException(status_code=500, detail="Failed to save custom cohort")
        
        # Save generated prompts
        cohort_prompts_data = [{
            'cohort_id': cohort_id,
            'prompts': prompts
        }]
        save_prompts_with_cohorts(session_id, cohort_prompts_data)
        
        logger.info(f" Generated {len(prompts)} prompts for custom cohort '{cohort_name}'")
        
        return {
            "cohort_id": cohort_id,
            "cohort_name": cohort_name,
            "cohort_description": cohort_description,
            "prompts": prompts,
            "message": f"Generated {len(prompts)} prompts for {cohort_name}"
        }
        
    except HTTPException as e:
        raise
    except Exception as e:
        logger.error(f"Error generating custom cohort prompts: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
    
@app.post("/api/analysis/execute-selected-prompts/{session_id}")
async def execute_selected_prompts(
    session_id: str,
    background_tasks: BackgroundTasks,
    request: dict
):
    """
    Execute analysis with user-selected/custom cohorts and prompts
    """
    try:
        # Check if session exists
        if session_id not in analysis_progress:
            # Try to create a progress entry if session exists in DB
            from services.database_manager import get_session_results
            session_data = get_session_results(session_id)
            
            if not session_data:
                raise HTTPException(status_code=404, detail="Session not found")
            
            # Initialize progress for existing session
            analysis_progress[session_id] = {
                "progress": 60,
                "current_step": "Ready for prompt selection",
                "status": "pending_selection",
                "session_id": session_id
            }
        
        # Extract request data
        selected_cohorts_data = request.get("selected_cohorts", [])
        custom_cohorts_data = request.get("custom_cohorts", [])
        selected_llms = request.get("selected_llms", [])
        
        # Validation
        total_cohorts = len(selected_cohorts_data) + len(custom_cohorts_data)
        
        if total_cohorts == 0:
            raise HTTPException(status_code=400, detail="No cohorts selected")
        
        if total_cohorts > 5:
            raise HTTPException(
                status_code=400,
                detail=f"Maximum 5 cohorts allowed. You selected {total_cohorts}."
            )
        
        if not selected_llms:
            raise HTTPException(status_code=400, detail="No LLMs selected")
        
        logger.info(f" Processing {total_cohorts} cohorts ({len(selected_cohorts_data)} selected, {len(custom_cohorts_data)} custom)")
        
        # Get generated cohorts for session
        from services.database_manager import (
            get_cohorts_for_session,
            save_custom_cohort,
            save_custom_prompts,
            get_prompt_count_for_cohort
        )
        
        all_cohorts = get_cohorts_for_session(session_id)
        
        # Build final prompt list
        final_prompts = []
        cohort_details = []
        
        # Process SELECTED cohorts
        for cohort_data in selected_cohorts_data:
            cohort_index = cohort_data.get("cohort_index")
            selected_prompt_indices = cohort_data.get("selected_prompt_indices", [])
            custom_prompts = cohort_data.get("custom_prompts", [])
            
            # Validate max 5 prompts per cohort
            total_prompts_in_cohort = len(selected_prompt_indices) + len(custom_prompts)
            if total_prompts_in_cohort > 5:
                raise HTTPException(
                    status_code=400,
                    detail=f"Cohort can have max 5 prompts. Cohort {cohort_index} has {total_prompts_in_cohort}."
                )
            
            if cohort_index < len(all_cohorts):
                cohort = all_cohorts[cohort_index]
                cohort_name = cohort['name']
                cohort_id = cohort['id']
                
                # Add selected generated prompts
                for prompt_idx in selected_prompt_indices:
                    if prompt_idx < len(cohort['prompts']):
                        prompt_text = cohort['prompts'][prompt_idx]['prompt_text']
                        final_prompts.append(prompt_text)
                
                # Add custom prompts if any
                if custom_prompts:
                    # Save custom prompts to database
                    save_custom_prompts(
                        session_id,
                        cohort_id,
                        custom_prompts,
                        start_index=len(cohort['prompts'])
                    )
                    final_prompts.extend(custom_prompts)
                
                cohort_details.append({
                    'type': 'selected',
                    'name': cohort_name,
                    'prompt_count': total_prompts_in_cohort
                })
                
                logger.info(f"   Selected cohort: {cohort_name} ({total_prompts_in_cohort} prompts)")
        
        # Process CUSTOM cohorts
        for idx, custom_cohort in enumerate(custom_cohorts_data):
            cohort_name = custom_cohort.get("name", f"Custom Topic {idx+1}")
            cohort_description = custom_cohort.get("description", "Custom user-defined cohort")
            custom_prompts = custom_cohort.get("prompts", [])
            
            # Validate max 5 prompts
            if len(custom_prompts) > 5:
                raise HTTPException(
                    status_code=400,
                    detail=f"Custom cohort '{cohort_name}' has {len(custom_prompts)} prompts. Max 5 allowed."
                )
            
            # Save custom cohort
            cohort_order = len(all_cohorts) + idx
            custom_cohort_id = save_custom_cohort(
                session_id,
                cohort_name,
                cohort_description,
                cohort_order
            )
            
            if custom_cohort_id > 0:
                # Save custom prompts
                save_custom_prompts(session_id, custom_cohort_id, custom_prompts)
                final_prompts.extend(custom_prompts)
                
                cohort_details.append({
                    'type': 'custom',
                    'name': cohort_name,
                    'prompt_count': len(custom_prompts)
                })
                
                logger.info(f"   Custom cohort: {cohort_name} ({len(custom_prompts)} prompts)")
        
        if not final_prompts:
            raise HTTPException(status_code=400, detail="No prompts to analyze")
        
        logger.info(f" Total prompts to execute: {len(final_prompts)}")
        logger.info(f"   Cohorts breakdown: {cohort_details}")
        
        # Continue analysis in background
        background_tasks.add_task(
            execute_prompts_workflow,
            session_id,
            final_prompts,
            selected_llms
        )
        
        # Update status
        analysis_progress[session_id]["status"] = "running"
        analysis_progress[session_id]["progress"] = 65
        
        return {
            "session_id": session_id,
            "status": "executing",
            "total_prompts": len(final_prompts),
            "total_cohorts": total_cohorts,
            "cohort_details": cohort_details,
            "message": f"Executing {len(final_prompts)} prompts across {total_cohorts} cohorts"
        }
        
    except HTTPException as e:
        raise
    except Exception as e:
        logger.error(f"Error executing selected prompts: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
        
@app.post("/api/analysis/validate-selection/{session_id}")
async def validate_selection(session_id: str, request: dict):
    """
    Validate user's cohort and prompt selection before execution.
    Returns validation errors if any.
    """
    try:
        selected_cohorts_data = request.get("selected_cohorts", [])
        custom_cohorts_data = request.get("custom_cohorts", [])
        
        errors = []
        
        # Check total cohorts
        total_cohorts = len(selected_cohorts_data) + len(custom_cohorts_data)
        if total_cohorts > 5:
            errors.append(f"Maximum 5 cohorts allowed. You selected {total_cohorts}.")
        
        if total_cohorts == 0:
            errors.append("Please select at least one cohort.")
        
        # Check prompts per cohort
        for idx, cohort_data in enumerate(selected_cohorts_data):
            selected_count = len(cohort_data.get("selected_prompt_indices", []))
            custom_count = len(cohort_data.get("custom_prompts", []))
            total = selected_count + custom_count
            
            if total > 5:
                errors.append(f"Cohort {idx+1} has {total} prompts. Maximum 5 allowed per cohort.")
            
            if total == 0:
                errors.append(f"Cohort {idx+1} has no prompts selected.")
                                                                                    
        for idx, custom_cohort in enumerate(custom_cohorts_data):
            prompt_count = len(custom_cohort.get("prompts", []))
            
            if prompt_count > 5:
                errors.append(f"Custom cohort '{custom_cohort.get('name', 'Unnamed')}' has {prompt_count} prompts. Maximum 5 allowed.")
            
            if prompt_count == 0:
                errors.append(f"Custom cohort '{custom_cohort.get('name', 'Unnamed')}' has no prompts.")
        
        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "total_cohorts": total_cohorts,
            "max_cohorts": 5
        }
        
    except Exception as e:
        logger.error(f"Error validating selection: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    
@app.get("/api/analysis/cohorts/{session_id}")
def get_analysis_cohorts(session_id: str):
    """
    Get cohorts and prompts for prompt selection UI
    """
    try:
        from services.database_manager import get_cohorts_for_session
        
        cohorts = get_cohorts_for_session(session_id)
        
        if not cohorts:
            raise HTTPException(status_code=404, detail="No cohorts found for this session")
        
        return {
            "session_id": session_id,
            "cohorts": cohorts,
            "total_prompts": sum(c['prompt_count'] for c in cohorts)
        }
        
    except HTTPException as e:
        raise
    except Exception as e:
        logger.error(f"Error retrieving cohorts: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
# ============= BACKGROUND TASKS =============
async def execute_analysis_workflow(
    session_id: str,
    brand_name: str,
    product_name: Optional[str],
    industry: Optional[str],
    website_url: Optional[str],
    selected_llms: List[str],
    regenerate_prompts: bool = True,
    custom_keywords: Optional[List[str]] = None,
    custom_competitors: Optional[List[str]] = None
):
    """   
    Cohort-based analysis workflow with custom competitor support
    Phase 1: Generate cohorts and prompts â†’ Wait for user selection
    Phase 2: Execute selected prompts (handled by separate function)
    """
    try:
        # Step 1: Deep Research (15%)
        update_progress(session_id, 15, " Conducting market research...")
        logger.info(f"Step 1: Deep Research for {brand_name}")
        
        research_data = conduct_deep_research(
            brand_name, 
            product_name, 
            website_url, 
            industry,
            custom_competitors=custom_competitors
        )
        
        # Step 2: Keywords (25%)
        update_progress(session_id, 25, " Processing keywords...")
        logger.info("Step 2: Keyword Extraction")
        if custom_keywords and len(custom_keywords) > 0:
            keywords = custom_keywords
            logger.info(f" Using {len(keywords)} custom keywords: {keywords}")
        else:
            keywords = extract_keywords(
                brand_name=brand_name, 
                research_data=research_data, 
                product_name=product_name, 
                industry=industry,
                num_keywords=20
            )
            logger.info(f" Extracted {len(keywords)} keywords from research")
            
        
        # Step 3: Generate Cohorts (35%)
        update_progress(session_id, 35, " Generating topic cohorts...")
        logger.info("Step 3: Cohort Generation")
        
        from services.cohort_generator import generate_cohorts
        
        num_cohorts = 5
        cohorts = generate_cohorts(
            brand_name=brand_name,
            research_context=research_data,
            keywords=keywords,
            industry=industry,
            num_cohorts=num_cohorts
        )
        
        if not cohorts:
            logger.warning("Cohort generation failed, using fallback")
            cohorts = [
                {'name': 'Brand Discovery', 'description': 'Finding and comparing brands', 'prompt_count': 3},
                {'name': 'Product Reviews', 'description': 'Reviews and ratings', 'prompt_count': 3},
                {'name': 'Buying Decisions', 'description': 'Purchase considerations', 'prompt_count': 3},
                {'name': 'Problem Solving', 'description': 'How-to and troubleshooting', 'prompt_count': 3},
                {'name': 'Industry Trends', 'description': 'Market trends and innovations', 'prompt_count': 3}
            ]
        save_session(session_id, brand_name, product_name, website_url, research_data, keywords, industry)
        # Save cohorts to database
        from services.database_manager import save_cohorts, save_prompts_with_cohorts
        cohort_ids = save_cohorts(session_id, cohorts)
        
        logger.info(f" Generated {len(cohorts)} cohorts:")
        for cohort in cohorts:
            logger.info(f"    {cohort['name']}: {cohort.get('prompt_count', 3)} prompts")
        
        # Step 4: Generate Prompts Per Cohort (50%)
        update_progress(session_id, 50, f" Generating prompts for {len(cohorts)} cohorts...")
        logger.info(f"Step 4: Generating cohort-specific prompts")
        
        from services.prompt_generator import generate_prompts_by_cohort
        
        all_prompts = []
        cohort_prompts_data = []
        
        for idx, (cohort, cohort_id) in enumerate(zip(cohorts, cohort_ids)):
            logger.info(f"   Generating prompts for cohort: {cohort['name']}")
            
            try:
                cohort_prompts = generate_prompts_by_cohort(
                    brand_name=brand_name,
                    cohort=cohort,
                    research_context=research_data,
                    keywords=keywords,
                    industry=industry
                )
                
                if cohort_prompts:
                    all_prompts.extend(cohort_prompts)
                    cohort_prompts_data.append({
                        'cohort_id': cohort_id,
                        'prompts': cohort_prompts
                    })
                    logger.info(f" Generated {len(cohort_prompts)} prompts")
                else:
                    logger.warning(f" No prompts generated for cohort: {cohort['name']}")
                    
            except Exception as e:
                logger.error(f" Error generating prompts for cohort {cohort['name']}: {str(e)}")
        
        if not all_prompts:
            raise Exception("Failed to generate any prompts across all cohorts")
        
        # Save prompts with cohort mapping
        save_prompts_with_cohorts(session_id, cohort_prompts_data)
        
        logger.info(f" Generated total {len(all_prompts)} prompts across {len(cohorts)} cohorts")
        
        # Save session metadata
        
        # Extract competitors
        if custom_competitors and len(custom_competitors) > 0:
            competitors_list = custom_competitors
            logger.info(f" Using {len(competitors_list)} custom competitors: {competitors_list}")
        else:
            competitors_list = research_data.get('competitors', [])
            logger.info(f" Extracted {len(competitors_list)} competitors from research: {competitors_list[:5]}")
        
        # Step 5: PAUSE HERE - Wait for user prompt selection
        update_progress(session_id, 60, " Prompts generated - awaiting your selection...")
        analysis_progress[session_id]["status"] = "pending_selection"
        analysis_progress[session_id]["cohorts"] = cohorts
        analysis_progress[session_id]["total_prompts"] = len(all_prompts)
        analysis_progress[session_id]["selected_llms"] = selected_llms
        analysis_progress[session_id]["competitors"] = competitors_list
        
        logger.info(f" Analysis paused at prompt selection stage for session {session_id}")
        logger.info(f"    Total prompts available: {len(all_prompts)}")
        logger.info(f"    User must now select prompts to continue analysis")
        
    except Exception as e:
        logger.error(f" Error in analysis workflow: {str(e)}", exc_info=True)
        analysis_progress[session_id]["status"] = "error"
        analysis_progress[session_id]["error"] = str(e)
async def execute_prompts_workflow(
    session_id: str,
    selected_prompts: List[str],
    selected_llms: List[str]
):
    """
    Phase 2 - Execute LLM analysis on user-selected prompts
    This runs after user selects prompts in the UI
    """
    try:
        logger.info(f" Starting execution of {len(selected_prompts)} selected prompts")
        logger.info(f"    LLMs: {selected_llms}")
        
        # Get session metadata
        from services.database_manager import get_session_results
        session_data = get_session_results(session_id)
        
        if not session_data or 'session' not in session_data:
            raise Exception(f"Session {session_id} not found in database")
        
        session_metadata = session_data.get('session')
        
        # Extract session details
        brand_name = session_metadata['brand_name']
        research_data = session_metadata.get('research_data', {})
        keywords = session_metadata.get('keywords', [])
        competitors_list = research_data.get('competitors', [])
        
        logger.info(f" Session context loaded:")
        logger.info(f"   Brand: {brand_name}")
        logger.info(f"   Keywords: {len(keywords)}")
        logger.info(f"   Competitors: {len(competitors_list)}")
        
        # Step 6: Execute LLMs (70%)
        update_progress(session_id, 70, f" Running {len(selected_llms)} LLMs on {len(selected_prompts)} prompts...")
        logger.info(f"Step 6: Executing LLMs: {selected_llms}")
        
        llm_responses = execute_prompts_multi_llm_sync(
            prompts=selected_prompts,
            llms=selected_llms,
            brand_name=brand_name
        )
        
        if not llm_responses:
            raise Exception("No LLM responses received")
        
        logger.info(f" Received {len(llm_responses)} LLM responses")
        
        # Step 7: Scoring (85%)
        update_progress(session_id, 85, " Calculating visibility scores...")
        logger.info("Step 7: Scoring")
        
        scored_results = calculate_scores(llm_responses, brand_name, keywords, competitors=competitors_list)
        logger.info(f" Scored {len(scored_results)} results")
        
        # Save LLM responses WITH CITATIONS to database
        logger.info(" Saving LLM responses and citations to database...")
        saved_count = 0
        
        for result in scored_results:
            try:
                prompt_id = create_prompt_id(session_id, result.get('prompt_index', 0))
                
                # Extract citations and prompt from the original llm_responses
                matching_response = next(
                    (r for r in llm_responses 
                    if r.get('prompt_index') == result.get('prompt_index') 
                    and r.get('llm_name') == result.get('llm_name')),
                    None
                )
                
                citations = matching_response.get('citations', []) if matching_response else []
                prompt_text = matching_response.get('prompt', '') if matching_response else result.get('prompt', '')
                
                # Save LLM response with citations
                save_llm_response(
                    prompt_id, 
                    session_id, 
                    result.get('llm_name'),
                    prompt_text,
                    result.get('response', ''),
                    citations=citations
                )
                
                # Ensure visibility score is in scores dict
                scores_dict = result.get('scores', {})
                if 'normalized_visibility' not in scores_dict and 'visibility_score' in result:
                    scores_dict['normalized_visibility'] = result.get('visibility_score', 0)
                
                # Save scoring results
                save_scoring_result(
                    prompt_id, 
                    session_id, 
                    result.get('llm_name'),
                    scores_dict
                )
                
                saved_count += 1
                
            except Exception as e:
                logger.warning(f" Could not save response: {str(e)}")
        
        logger.info(f" Saved {saved_count}/{len(scored_results)} responses to database")
        
        # Step 8: Share of Voice (95%)
        update_progress(session_id, 95, " Computing share of voice...")
        logger.info("Step 8: Share of Voice")
        
        sov_data = None
        
        # Filter out the main brand from competitors list
        if competitors_list:
            cleaned_competitors = [
                c for c in competitors_list 
                if c.lower().strip() != brand_name.lower().strip()
            ]
            
            if cleaned_competitors:
                try:
                    logger.info(f"Found {len(cleaned_competitors)} competitors (excluding main brand): {cleaned_competitors}")
                    save_competitors(session_id, cleaned_competitors)
                    
                    # Calculate Share of Voice
                    sov_data = calculate_share_of_voice(scored_results, cleaned_competitors)
                    
                    if sov_data and 'ranked_brands' in sov_data:
                        ranked_brands = sov_data.get('ranked_brands', [])
                        logger.info(f"Saving SOV for {len(ranked_brands)} brands")
                        
                        for rank_index, brand_data in enumerate(ranked_brands, 1):
                            try:
                                brand_name_sov = brand_data.get('brand_name', 'Unknown')
                                sov_scores_dict = {
                                    'normalized_visibility': float(brand_data.get('normalized_visibility', 0)),
                                    'average_positioning': float(brand_data.get('average_positioning', 0)),
                                    'weighted_score': float(brand_data.get('weighted_score', 0)),
                                    'total_mentions': int(brand_data.get('total_mentions', 0))
                                }
                                
                                save_share_of_voice(
                                    session_id,
                                    brand_name_sov,
                                    sov_scores_dict,
                                    rank_index
                                )
                                logger.info(f"  âœ” Saved SOV for {brand_name_sov} (Rank {rank_index})")
                            except Exception as e:
                                logger.warning(f"Could not save SOV for {brand_data.get('brand_name', 'Unknown')}: {str(e)}")
                        
                        logger.info(f" Share of Voice saved: {len(ranked_brands)} brands")
                    else:
                        logger.warning(" ï¸ Share of Voice missing 'ranked_brands' key")
                        
                except Exception as e:
                    logger.error(f" Error calculating Share of Voice: {str(e)}", exc_info=True)
                    sov_data = None
            else:
                logger.info(" ï¸ Competitor list empty after removing main brand.")
                sov_data = None
        else:
            logger.info(" ï¸ No competitors found - skipping Share of Voice")
            sov_data = None
        
        # Aggregate results
        summary = aggregate_results(scored_results)
        save_brand_score_summary(session_id, brand_name, summary)
        
        # Step 9: Complete (100%)
        update_progress(session_id, 100, " Analysis complete!")
        analysis_progress[session_id]["status"] = "completed"
        
        logger.info(f" Analysis completed for {brand_name}")
        logger.info(f"   - Selected Prompts: {len(selected_prompts)}")
        logger.info(f"   - LLM Responses: {len(llm_responses)}")
        logger.info(f"   - Scored Results: {len(scored_results)}")
        logger.info(f"   - Share of Voice: {'Yes' if sov_data else 'No'}")
        
    except Exception as e:
        logger.error(f" Error in prompt execution workflow: {str(e)}", exc_info=True)
        analysis_progress[session_id]["status"] = "error"
        analysis_progress[session_id]["error"] = str(e)
def update_progress(session_id: str, progress: int, step: str):
    """Update analysis progress"""
    if session_id in analysis_progress:
        analysis_progress[session_id]["progress"] = progress
        analysis_progress[session_id]["current_step"] = step
        logger.info(f"[{session_id}] {progress}% - {step}")
from services.database_manager import get_brand_visibility_history
@app.get("/api/brand-history/{brand_name}")
async def get_brand_history(brand_name: str):
    """
    Get brand visibility history across all analysis dates
    """
    try:
        history = get_brand_visibility_history(brand_name)
        
        if not history:
            raise HTTPException(
                status_code=404,
                detail=f"No analysis history found for brand: {brand_name}"
            )
        
        return {
            "brand_name": brand_name,
            "history": history,
            "total_analyses": len(history)
        }
    except Exception as e:
        logger.error(f"Error fetching brand history: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
@app.get("/api/brands")
def get_all_brands():
    """Get all unique brands for dropdown selector"""
    try:
        brands = get_all_unique_brands()
        return {"brands": brands}
    except Exception as e:
        logger.error(f"Error fetching brands: {str(e)}")
        return {"brands": [], "error": str(e)}
@app.get("/api/recent-analyses-by-brand/{brand_name}")
def get_recent_analyses_by_brand(brand_name: str, limit: int = 20):
    """Get recent analyses for a specific brand"""
    try:
        sessions = get_recent_sessions_by_brand(brand_name, limit)
        return {"sessions": sessions}
    except Exception as e:
        logger.error(f"Error fetching analyses for brand {brand_name}: {str(e)}")
        return {"sessions": [], "error": str(e)}
@app.get("/api/visibility-history/brand-product/{brand_name}/{product_name}")
def get_brand_product_history(brand_name: str, product_name: str):
    """Get visibility history for brand + product combination"""
    try:
        history = get_product_specific_visibility_history(brand_name, product_name)
        return {"history": history}
    except Exception as e:
        logger.error(f"Error fetching product visibility history: {str(e)}")
        return {"history": [], "error": str(e)}
    
def get_llm_names_from_session(session_id: str) -> List[str]:
    """Get LLM names used in a session - using Supabase"""
    try:
        response = supabase.table('llm_responses').select('llm_name').eq('session_id', session_id).execute()
        llm_names = list(set(row['llm_name'] for row in response.data))
        return llm_names
    except Exception as e:
        logger.error(f"Error getting LLM names: {str(e)}")
        return []
@app.post("/api/reanalyze-with-same-prompts/{session_id}")
async def reanalyze_with_same_prompts(
    session_id: str,
    background_tasks: BackgroundTasks
):
    """Re-analyze with the same prompts from a previous session"""
    try:
        # Get original session details
        original_session = get_session_results(session_id)
        if not original_session:
            raise HTTPException(status_code=404, detail="Original session not found")
        
        session_metadata = original_session.get('session')
        if not session_metadata:
            raise HTTPException(status_code=404, detail="Original session metadata not found")
        
        # Extract metadata
        brand_name = session_metadata['brand_name']
        product_name = session_metadata.get('product_name')
        website_url = session_metadata.get('website_url')
        research_data = session_metadata.get('research_data', {})
        keywords = session_metadata.get('keywords', [])
        
        # Get prompts and LLMs
        prompts = get_saved_prompts_for_analysis(session_id)
        llm_names = get_llm_names_from_session(session_id)
        
        if not prompts:
            raise HTTPException(status_code=400, detail="No prompts found for this session")
        if not llm_names:
            logger.warning("No LLM names found in original session, defaulting to Claude")
            llm_names = ['Claude']
        
        # Create new session ID
        new_session_id = create_session_id(brand_name, product_name)
        
        # Save new session
        save_session(
            new_session_id,
            brand_name,
            product_name,
            website_url,
            research_data,
            keywords,
            session_metadata.get('industry') 
        )
        
        # Initialize progress tracking for the new session
        analysis_progress[new_session_id] = {
            "progress": 0,
            "current_step": "Initializing Re-analysis...",
            "status": "running",
            "session_id": new_session_id
        }
        # Run analysis with saved prompts
        background_tasks.add_task(
            run_analysis_with_saved_prompts,
            new_session_id,
            brand_name,
            prompts,
            llm_names,
            research_data,
            keywords
        )
        
        return {
            "new_session_id": new_session_id,
            "message": "Re-analysis started with same prompts",
            "status": "processing"
        }
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.error(f"Error in re-analysis: {str(e)}", exc_info=True)
        if 'new_session_id' in locals() and new_session_id in analysis_progress:
            analysis_progress[new_session_id]["status"] = "error"
            analysis_progress[new_session_id]["error"] = str(e)
        raise HTTPException(status_code=500, detail=str(e))
    
async def run_analysis_with_saved_prompts(
    session_id: str,
    brand_name: str,
    prompts: list,
    llm_names: list,
    research_data: Optional[dict] = None,
    keywords: Optional[list] = None
):
    """Execute analysis using pre-saved prompts"""
    update_progress(session_id, 10, " Re-executing LLMs with saved prompts...")
    try:
        if not research_data:
            research_data = {}
        if not keywords:
            keywords = []
            
        competitors_list = research_data.get('competitors', [])
        product_name = research_data.get('product_name')
        
        # If no competitors in research_data, check database
        if not competitors_list:
            logger.warning(" ï¸ No competitors in research_data, checking database...")
            try:
                response = supabase.table('competitors').select('competitor_name').eq('session_id', session_id).order('rank').limit(10).execute()
                
                if response.data:
                    competitors_list = [row['competitor_name'] for row in response.data]
                    logger.info(f" Found {len(competitors_list)} competitors from database: {competitors_list}")
                else:
                    logger.warning(f" ï¸ No competitors found in database for session: {session_id}")
            except Exception as e:
                logger.error(f"Error querying database for competitors: {str(e)}")
        
        logger.info(f" Final data - Competitors: {len(competitors_list)}, Keywords: {len(keywords)}")
        # Step 1: Execute prompts with multiple LLMs
        llm_responses = execute_prompts_multi_llm_sync(
            prompts=prompts,
            llms=llm_names,
            brand_name=brand_name
        )
        if not llm_responses:
            raise Exception("No LLM responses received in re-analysis")
        update_progress(session_id, 60, " Recalculating scores...")
        # Step 2: Calculate scores
        scored_results = calculate_scores(llm_responses, brand_name, keywords, competitors=competitors_list)
        # Step 3: Save LLM responses and scores
        for result in scored_results:
            prompt_index = result.get('prompt_index', 0)
            prompt_id = create_prompt_id(session_id, prompt_index)
            matching_response = next(
                (r for r in llm_responses
                if r.get('prompt_index') == prompt_index
                and r.get('llm_name') == result.get('llm_name')),
                None
            )
            citations = matching_response.get('citations', []) if matching_response else []
            prompt_text = matching_response.get('prompt', '') if matching_response else result.get('prompt', '')
            save_llm_response(
                prompt_id,
                session_id,
                result.get('llm_name'),
                prompt_text,
                result.get('response', ''),
                citations=citations
            )
            save_scoring_result(
                prompt_id,
                session_id,
                result.get('llm_name'),
                result.get('scores', {})
            )
        logger.info(f" Saving {len(prompts)} prompts for re-analysis session {session_id}")
        try:
            from services.database_manager import save_prompts_to_db
            save_prompts_to_db(brand_name, prompts, product_name)
            logger.info(f" Prompts saved successfully for brand: {brand_name}")
        except Exception as e:
            logger.warning(f"Could not save prompts for re-analysis: {str(e)}")
        update_progress(session_id, 80, " Computing Share of Voice...")
        # Step 4: Share of Voice
        if competitors_list:
            try:
                save_competitors(session_id, competitors_list)
                logger.info(f" Saved {len(competitors_list)} competitors for session {session_id}")
                sov_data = calculate_share_of_voice(scored_results, competitors_list)
                if sov_data and 'ranked_brands' in sov_data:
                    logger.info(f" Saving Share of Voice for {len(sov_data['ranked_brands'])} brands in session {session_id}")
                    for rank_index, brand_data in enumerate(sov_data['ranked_brands'], 1):
                        sov_scores_dict = {
                            'normalized_visibility': float(brand_data.get('normalized_visibility', 0)),
                            'average_positioning': float(brand_data.get('average_positioning', 0)),
                            'weighted_score': float(brand_data.get('weighted_score', 0)),
                        }
                        save_share_of_voice(
                            session_id,
                            brand_data.get('brand_name', 'Unknown'),
                            sov_scores_dict,
                            rank_index
                        )
                    logger.info(f" Share of Voice calculation complete for session {session_id}")
                else:
                    logger.warning(f" ï¸ No SOV data generated for session {session_id}")
            except Exception as e:
                logger.error(f" Error calculating Share of Voice in re-analysis: {str(e)}", exc_info=True)
        else:
            logger.info(f"â„¹ï¸ No competitors provided for session {session_id} - skipping Share of Voice calculation")
        # Step 5: Aggregate results
        update_progress(session_id, 90, " Aggregating results...")
        summary = aggregate_results(scored_results)
        save_brand_score_summary(session_id, brand_name, summary)
        # Step 6: Complete
        update_progress(session_id, 100, " Re-analysis complete!")
        analysis_progress[session_id]["status"] = "completed"
        logger.info(f" Re-analysis completed for session {session_id}")
    except Exception as e:
        logger.error(f" Error during re-analysis execution for {session_id}: {str(e)}", exc_info=True)
        update_progress(session_id, 100, f" Error: {str(e)}")
        analysis_progress[session_id]["status"] = "error"
        analysis_progress[session_id]["error"] = str(e)
@app.get("/api/same-prompts-history/{session_id}")
def get_same_prompts_history(session_id: str):
    """Get visibility history for when same prompts are analyzed again"""
    try:
        from services.database_manager import get_session_results_aggregated
        
        original_results = get_session_results_aggregated(session_id)
        if not original_results:
            raise HTTPException(status_code=404, detail="Session not found")
        
        brand_name = original_results.get('brand_name')
        product_name = original_results.get('product_name', '')
        
        if not brand_name:
            logger.error(f"No brand_name found in session {session_id}")
            return {"history": [], "error": "Brand name not found"}
        
        logger.info(f" Fetching same prompts history for brand: {brand_name}, session: {session_id}")
        
        # Get saved prompts
        prompts = get_saved_prompts_for_analysis(session_id)
        if not prompts:
            logger.info(f"No prompts found for session {session_id}")
            return {"history": [], "message": "No prompts found"}
        
        logger.info(f"Found {len(prompts)} prompts for matching")
        
        # Get history
        history = get_visibility_history_for_same_prompts(brand_name, product_name, prompts)
        
        logger.info(f" Returning {len(history)} data points for same prompts history")
        return {"history": history}
        
    except Exception as e:
        logger.error(f"Error fetching same prompts history: {str(e)}", exc_info=True)
        return {"history": [], "error": str(e)}
# ============= RUN =============
if __name__ == "__main__":
    import uvicorn
    
    print("\n" + "="*60)
    print(" BRAND VISIBILITY ANALYZER - LOCAL BACKEND")
    print("="*60)
    print(" API running at: http://localhost:8000")
    print(" API Docs at: http://localhost:8000/docs")
    print(" ReDoc at: http://localhost:8000/redoc")
    print(" Database: Supabase")
    print("\n Press Ctrl+C to stop\n")
    
    uvicorn.run(
        "app:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
        log_level="info"
    )