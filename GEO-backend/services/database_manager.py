import os
import json
from datetime import datetime
from typing import List, Dict, Any, Optional
import logging
from urllib.parse import urlparse
from collections import Counter
from supabase import create_client, Client
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# Initialize Supabase client
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("SUPABASE_URL and SUPABASE_KEY must be set in environment variables")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

def init_database():
    """
    Initialize Supabase database with schema
    Note: Tables should be created via Supabase SQL Editor using the schema below
    """
    logger.info("✅ Using Supabase database")
    logger.info("⚠️  Ensure tables are created in Supabase SQL Editor with the following schema:")
    
    schema_sql = """
    -- Main analysis sessions table
    CREATE TABLE IF NOT EXISTS analysis_sessions (
        session_id TEXT PRIMARY KEY,
        brand_name TEXT NOT NULL,
        product_name TEXT,
        industry TEXT,
        website_url TEXT,
        timestamp TEXT NOT NULL,
        research_data JSONB,
        keywords JSONB
    );
    
    -- LLM responses table
    CREATE TABLE IF NOT EXISTS llm_responses (
        id SERIAL PRIMARY KEY,
        prompt_id TEXT NOT NULL,
        session_id TEXT NOT NULL,
        llm_name TEXT NOT NULL,
        prompt_text TEXT NOT NULL,
        response_text TEXT NOT NULL,
        citations JSONB,
        timestamp TEXT NOT NULL,
        FOREIGN KEY (session_id) REFERENCES analysis_sessions(session_id)
    );
    
    -- Scoring results table
    CREATE TABLE IF NOT EXISTS scoring_results (
        id SERIAL PRIMARY KEY,
        prompt_id TEXT NOT NULL,
        session_id TEXT NOT NULL,
        llm_name TEXT NOT NULL,
        brand_mention_score REAL,
        position_score REAL,
        description_richness_score REAL,
        keyword_strength_score REAL,
        total_score REAL,
        normalized_visibility REAL,
        average_positioning REAL,
        weighted_score REAL,
        brand_position INTEGER,
        total_items INTEGER,
        timestamp TEXT NOT NULL,
        FOREIGN KEY (session_id) REFERENCES analysis_sessions(session_id)
    );
    
    -- Competitors table
    CREATE TABLE IF NOT EXISTS competitors (
        id SERIAL PRIMARY KEY,
        session_id TEXT NOT NULL,
        competitor_name TEXT NOT NULL,
        rank INTEGER,
        FOREIGN KEY (session_id) REFERENCES analysis_sessions(session_id)
    );
    
    -- Share of Voice results table
    CREATE TABLE IF NOT EXISTS share_of_voice (
        id SERIAL PRIMARY KEY,
        session_id TEXT NOT NULL,
        brand_name TEXT NOT NULL,
        normalized_visibility REAL,
        average_positioning REAL,
        weighted_score REAL,
        rank INTEGER,
        timestamp TEXT NOT NULL,
        FOREIGN KEY (session_id) REFERENCES analysis_sessions(session_id)
    );
    
    -- Saved prompts table
    CREATE TABLE IF NOT EXISTS saved_prompts (
        id SERIAL PRIMARY KEY,
        brand_name TEXT NOT NULL,
        product_name TEXT,
        prompts_json JSONB NOT NULL,
        timestamp TEXT NOT NULL,
        UNIQUE(brand_name, product_name)
    );
    
    -- Cohorts table
    CREATE TABLE IF NOT EXISTS cohorts (
        id SERIAL PRIMARY KEY,
        session_id TEXT NOT NULL,
        cohort_name TEXT NOT NULL,
        cohort_description TEXT,
        prompt_count INTEGER,
        cohort_order INTEGER,
        timestamp TEXT NOT NULL,
        FOREIGN KEY (session_id) REFERENCES analysis_sessions(session_id)
    );
    
    -- Prompts with cohort mapping table
    CREATE TABLE IF NOT EXISTS prompts_cohort_mapping (
        id SERIAL PRIMARY KEY,
        session_id TEXT NOT NULL,
        cohort_id INTEGER NOT NULL,
        prompt_text TEXT NOT NULL,
        prompt_index INTEGER,
        selected BOOLEAN DEFAULT FALSE,
        timestamp TEXT NOT NULL,
        FOREIGN KEY (session_id) REFERENCES analysis_sessions(session_id),
        FOREIGN KEY (cohort_id) REFERENCES cohorts(id)
    );
    """
    
    logger.info("📋 Copy the above SQL to Supabase SQL Editor to create tables")
    return True

def create_session_id(brand_name: str, product_name: Optional[str] = None) -> str:
    """Create unique session ID from brand name, product name, and timestamp"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if product_name:
        return f"{brand_name.replace(' ', '_')}_{product_name.replace(' ', '_')}_{timestamp}"
    return f"{brand_name.replace(' ', '_')}_{timestamp}"

def create_prompt_id(session_id: str, prompt_index: int) -> str:
    """Create unique prompt ID"""
    return f"{session_id}_prompt_{prompt_index}"

def save_session(session_id: str, brand_name: str, product_name: Optional[str] = None, 
                 website_url: Optional[str] = None, research_data: Optional[Dict] = None,
                 keywords: Optional[List[str]] = None, industry: Optional[str] = None):
    """Save analysis session metadata"""
    try:
        timestamp = datetime.now().isoformat()
        
        data = {
            'session_id': session_id,
            'brand_name': brand_name,
            'product_name': product_name,
            'industry': industry,
            'website_url': website_url,
            'timestamp': timestamp,
            'research_data': research_data,  # Supabase handles JSONB automatically
            'keywords': keywords
        }
        
        supabase.table('analysis_sessions').insert(data).execute()
        logger.info(f"✅ Saved session: {session_id}")
    except Exception as e:
        logger.error(f"Error saving session: {str(e)}")
        raise

def save_llm_response(prompt_id: str, session_id: str, llm_name: str, 
                     prompt_text: str, response_text: str, citations: Optional[List[str]] = None):
    """Save LLM response with citations"""
    try:
        timestamp = datetime.now().isoformat()
        
        data = {
            'prompt_id': prompt_id,
            'session_id': session_id,
            'llm_name': llm_name,
            'prompt_text': prompt_text,
            'response_text': response_text,
            'citations': citations,
            'timestamp': timestamp
        }
        
        supabase.table('llm_responses').insert(data).execute()
    except Exception as e:
        logger.error(f"Error saving LLM response: {str(e)}")
        raise

def save_scoring_result(prompt_id: str, session_id: str, llm_name: str, scores: Dict[str, Any]):
    """Save scoring results for a prompt-LLM combination"""
    try:
        timestamp = datetime.now().isoformat()
        
        data = {
            'prompt_id': prompt_id,
            'session_id': session_id,
            'llm_name': llm_name,
            'brand_mention_score': scores.get('brand_mention_score', 0),
            'position_score': scores.get('position_score', 0),
            'description_richness_score': scores.get('description_richness_score', 0),
            'keyword_strength_score': scores.get('keyword_strength_score', 0),
            'total_score': scores.get('total_score', 0),
            'normalized_visibility': scores.get('normalized_visibility', 0),
            'average_positioning': scores.get('average_positioning', 0),
            'weighted_score': scores.get('weighted_score', 0),
            'brand_position': scores.get('brand_position', 0),
            'total_items': scores.get('total_items', 0),
            'timestamp': timestamp
        }
        
        supabase.table('scoring_results').insert(data).execute()
    except Exception as e:
        logger.error(f"Error saving scoring result: {str(e)}")
        raise

def save_competitors(session_id: str, competitors: list):
    """Save competitor names for a session"""
    try:
        data = [
            {
                'session_id': session_id,
                'competitor_name': competitor,
                'rank': rank
            }
            for rank, competitor in enumerate(competitors, 1)
        ]
        
        supabase.table('competitors').insert(data).execute()
        logger.info(f"✓ Saved {len(competitors)} competitors for session {session_id}")
    except Exception as e:
        logger.error(f"Error saving competitors: {str(e)}")
        raise

def save_share_of_voice(session_id: str, brand_name: str, sov_scores: Dict[str, Any], rank: int):
    """Save Share of Voice results"""
    try:
        timestamp = datetime.now().isoformat()
        
        data = {
            'session_id': session_id,
            'brand_name': brand_name,
            'normalized_visibility': sov_scores.get('normalized_visibility', 0),
            'average_positioning': sov_scores.get('average_positioning', 0),
            'weighted_score': sov_scores.get('weighted_score', 0),
            'rank': rank,
            'timestamp': timestamp
        }
        
        supabase.table('share_of_voice').insert(data).execute()
    except Exception as e:
        logger.error(f"Error saving share of voice: {str(e)}")
        raise

def save_brand_score_summary(session_id: str, brand_name: str, summary: Dict[str, Any]):
    """Save aggregated brand score summary for a session"""
    try:
        timestamp = datetime.now().isoformat()
        summary_prompt_id = f"{session_id}_summary"
        
        total_prompts = summary.get('total_prompts', 0)
        total_mentions = summary.get('total_mentions', 0)
        mention_rate = summary.get('mention_rate', 0)
        
        mention_based_visibility = mention_rate
        
        data = {
            'prompt_id': summary_prompt_id,
            'session_id': session_id,
            'llm_name': 'SUMMARY',
            'brand_mention_score': total_mentions,
            'position_score': summary.get('avg_position', 0),
            'description_richness_score': 0,
            'keyword_strength_score': 0,
            'total_score': mention_based_visibility,
            'normalized_visibility': mention_based_visibility,
            'average_positioning': summary.get('avg_position', 0),
            'weighted_score': mention_based_visibility,
            'brand_position': 0,
            'total_items': total_prompts,
            'timestamp': timestamp
        }
        
        supabase.table('scoring_results').insert(data).execute()
        logger.info(f"✅ Saved brand score summary for session {session_id}: {mention_based_visibility:.2f}% visibility ({total_mentions}/{total_prompts})")
    except Exception as e:
        logger.error(f"Error saving brand score summary: {str(e)}")
        raise

def get_session_results(session_id: str) -> Dict[str, Any]:
    """Retrieve all results for a session"""
    try:
        # Get session metadata
        session_response = supabase.table('analysis_sessions').select('*').eq('session_id', session_id).execute()
        session = session_response.data[0] if session_response.data else None
        
        # Get LLM responses
        responses_response = supabase.table('llm_responses').select('*').eq('session_id', session_id).execute()
        responses = responses_response.data
        
        # Get scoring results
        scores_response = supabase.table('scoring_results').select('*').eq('session_id', session_id).execute()
        scores = scores_response.data
        
        # Get competitors
        competitors_response = supabase.table('competitors').select('*').eq('session_id', session_id).order('rank').execute()
        competitors = competitors_response.data
        
        # Get Share of Voice
        sov_response = supabase.table('share_of_voice').select('*').eq('session_id', session_id).order('rank').execute()
        sov = sov_response.data
        
        return {
            'session': session,
            'responses': responses,
            'scores': scores,
            'competitors': competitors,
            'share_of_voice': sov
        }
    except Exception as e:
        logger.error(f"Error getting session results: {str(e)}")
        return None

def get_all_sessions() -> List[Dict[str, Any]]:
    """Get list of all analysis sessions"""
    try:
        response = supabase.table('analysis_sessions').select(
            'session_id, brand_name, product_name, timestamp'
        ).order('timestamp', desc=True).execute()
        
        return response.data
    except Exception as e:
        logger.error(f"Error getting all sessions: {str(e)}")
        return []

def get_brand_visibility_history(brand_name: str) -> List[Dict[str, Any]]:
    """
    Returns mention-based visibility data grouped by session
    Visibility = (prompts with brand mentions / total prompts) * 100
    """
    try:
        # Get all sessions for this brand
        sessions_response = supabase.table('analysis_sessions').select(
            'session_id, brand_name, timestamp'
        ).eq('brand_name', brand_name).order('timestamp').execute()
        
        sessions = sessions_response.data
        
        if not sessions:
            logger.warning(f"No sessions found for brand: {brand_name}")
            return []
        
        result = []
        
        for session in sessions:
            session_id = session['session_id']
            
            # Get scoring results for this session (excluding SUMMARY)
            scores_response = supabase.table('scoring_results').select(
                'prompt_id, brand_mention_score'
            ).eq('session_id', session_id).neq('llm_name', 'SUMMARY').execute()
            
            scoring_results = scores_response.data
            
            total_prompts = len(scoring_results)
            mentions = sum(1 for s in scoring_results if s['brand_mention_score'] > 0)
            
            visibility = (mentions / total_prompts * 100) if total_prompts > 0 else 0
            
            timestamp = session['timestamp']
            date = timestamp.split('T')[0] if 'T' in timestamp else timestamp.split(' ')[0]
            
            result.append({
                'date': date,
                'timestamp': timestamp,
                'visibility': round(float(visibility), 2),
                'session_id': session_id,
                'brand_name': brand_name
            })
        
        logger.info(f"✅ Retrieved {len(result)} historical sessions for brand: {brand_name}")
        return result
        
    except Exception as e:
        logger.error(f"❌ Error getting brand visibility history for {brand_name}: {str(e)}")
        return []

def get_llm_aggregate_scores(session_id: str, llm_name: str) -> Dict[str, float]:
    """Get aggregate scores for a specific LLM in a session"""
    try:
        response = supabase.table('scoring_results').select(
            'normalized_visibility, average_positioning, weighted_score'
        ).eq('session_id', session_id).eq('llm_name', llm_name).execute()
        
        results = response.data
        
        if not results:
            return {
                'avg_visibility': 0,
                'avg_positioning': 0,
                'avg_weighted_score': 0,
                'total_prompts': 0
            }
        
        total_prompts = len(results)
        avg_visibility = sum(r['normalized_visibility'] for r in results) / total_prompts
        
        positioning_scores = [r['average_positioning'] for r in results if r['average_positioning'] > 0]
        avg_positioning = sum(positioning_scores) / len(positioning_scores) if positioning_scores else 0
        
        avg_weighted = sum(r['weighted_score'] for r in results) / total_prompts
        
        return {
            'avg_visibility': round(avg_visibility, 2),
            'avg_positioning': round(avg_positioning, 2),
            'avg_weighted_score': round(avg_weighted, 2),
            'total_prompts': total_prompts
        }
    except Exception as e:
        logger.error(f"Error getting LLM aggregate scores: {str(e)}")
        return {'avg_visibility': 0, 'avg_positioning': 0, 'avg_weighted_score': 0, 'total_prompts': 0}

def get_saved_prompts(brand_name: str, product_name: Optional[str] = None) -> Optional[List[str]]:
    """Get saved prompts for a brand/product"""
    try:
        query = supabase.table('saved_prompts').select('prompts_json').eq('brand_name', brand_name)
        
        if product_name:
            query = query.eq('product_name', product_name)
        else:
            query = query.is_('product_name', 'null')
        
        response = query.execute()
        
        if response.data:
            return response.data[0]['prompts_json']
        return None
    except Exception as e:
        logger.error(f"Error retrieving saved prompts: {str(e)}")
        return None

def save_prompts_to_db(brand_name: str, prompts: List[str], product_name: Optional[str] = None):
    """Save prompts to database"""
    try:
        timestamp = datetime.now().isoformat()
        
        data = {
            'brand_name': brand_name,
            'product_name': product_name,
            'prompts_json': prompts,
            'timestamp': timestamp
        }
        
        # Upsert (insert or update if exists)
        supabase.table('saved_prompts').upsert(data).execute()
    except Exception as e:
        logger.error(f"Error saving prompts: {str(e)}")
        raise

def get_session_results_aggregated(session_id: str):
    """Get aggregated results for a specific session with mention-based visibility"""
    try:
        logger.info(f"🔍 Fetching aggregated results for session: {session_id}")
        
        # Get session metadata
        session_response = supabase.table('analysis_sessions').select('*').eq('session_id', session_id).execute()
        
        if not session_response.data:
            return None
        
        session_dict = session_response.data[0]
        brand_name = session_dict.get('brand_name', 'Unknown')

        # Get LLM responses
        llm_response = supabase.table('llm_responses').select('*').eq('session_id', session_id).order('id').execute()
        llm_rows = llm_response.data
        
        # Get scoring results
        scoring_response = supabase.table('scoring_results').select('*').eq('session_id', session_id).execute()
        scoring_results = scoring_response.data
        
        llm_responses = []
        all_citations = []

        for row in llm_rows:
            response_text = row.get('response_text', '')
            prompt_text = row.get('prompt_text', '').strip() or 'Source Unknown'
            llm_name = row.get('llm_name', 'Unknown')
            prompt_id = row.get('prompt_id')

            citations = row.get('citations', []) or []

            visibility_score = 0
            matching_score = next(
                (s for s in scoring_results if s.get('prompt_id') == prompt_id and s.get('llm_name') == llm_name),
                None
            )
            if matching_score:
                visibility_score = float(matching_score.get('normalized_visibility', 0))

            llm_responses.append({
                'prompt': prompt_text,
                'response': response_text,
                'llm_name': llm_name,
                'citations': citations,
                'visibility_score': visibility_score
            })
            all_citations.extend(citations)

        # Domain citations
        domain_citations = []
        if all_citations:
            domains = []
            for citation_url in all_citations:
                try:
                    parsed = urlparse(citation_url)
                    domain = parsed.netloc or parsed.path
                    if domain:
                        domains.append(domain.replace('www.', ''))
                except:
                    continue
            
            if domains:
                domain_counts = Counter(domains)
                total_citations = len(domains)
                domain_citations = [
                    {'domain': d, 'citations': c, 'percentage': round((c/total_citations*100), 1)}
                    for d, c in domain_counts.most_common(10)
                ]
        
        # Calculate mention-based visibility metrics
        non_summary_scores = [s for s in scoring_results if s.get('llm_name') != 'SUMMARY']
        
        # FIXED: Denominator should be total responses (Prompts * LLMs), not just unique prompt IDs
        # Using unique prompt IDs caused percentages > 100% when using multiple LLMs
        total_prompts_analyzed = len(non_summary_scores)
        
        total_mentions = sum(1 for s in non_summary_scores if s.get('brand_mention_score', 0) > 0)
        
        positioned_scores = [s for s in non_summary_scores if s.get('average_positioning', 0) > 0]
        avg_position = sum(s['average_positioning'] for s in positioned_scores) / len(positioned_scores) if positioned_scores else 0
        
        mention_based_visibility = (total_mentions / total_prompts_analyzed * 100) if total_prompts_analyzed > 0 else 0
        
        logger.info(f"✅ Calculated mention-based visibility: {mention_based_visibility:.2f}% ({total_mentions}/{total_prompts_analyzed} prompts)")
        
        # Share of Voice
        sov_response = supabase.table('share_of_voice').select('*').eq('session_id', session_id).order('rank').execute()
        sov_rows = sov_response.data
        
        brand_scores = []
        share_of_voice = []

        total_sov_mass = 0
        temp_sov_data = []

        if sov_rows:
            for row in sov_rows:
                mass = float(row.get('normalized_visibility', 0))
                total_sov_mass += mass
                temp_sov_data.append(row)
        else:
            total_sov_mass = mention_based_visibility
            temp_sov_data.append({
                'brand_name': brand_name,
                'normalized_visibility': mention_based_visibility,
                'average_positioning': avg_position,
                'total_mentions': total_mentions
            })

        for r in temp_sov_data:
            brand = r.get('brand_name', 'Unknown')
            sov_visibility = float(r.get('normalized_visibility', 0))
            
            if total_sov_mass > 0:
                pie_slice_percentage = (sov_visibility / total_sov_mass) * 100
            else:
                pie_slice_percentage = 0

            # For the main brand, we use the recalculated aggregate
            if brand == brand_name:
                display_visibility = mention_based_visibility
            else:
                display_visibility = sov_visibility
            
            brand_scores.append({
                'brand': brand,
                'mention_count': total_mentions if brand == brand_name else r.get('rank', 0),
                'average_position': float(r.get('average_positioning', 0)),
                'visibility_score': display_visibility,
                'mention_rate': display_visibility / 100,
                'rank': r.get('rank', 0)
            })
            
            share_of_voice.append({
                'brand': brand,
                'percentage': round(pie_slice_percentage, 1),
                'mention_count': r.get('total_mentions', 0)
            })

        # Competitors
        competitors_response = supabase.table('competitors').select('competitor_name').eq('session_id', session_id).order('rank').execute()
        competitors = [row['competitor_name'] for row in competitors_response.data]
        
        return {
            'session_id': session_id,
            'brand_name': brand_name,
            'num_prompts': total_prompts_analyzed,
            'brand_scores': brand_scores,
            'share_of_voice': share_of_voice,
            'llm_responses': llm_responses,
            'domain_citations': domain_citations,
            'competitors': competitors,
            'created_at': session_dict.get('timestamp', ''),
            'average_visibility_score': mention_based_visibility,
            'average_position': avg_position,
            'average_mentions': total_mentions
        }
    except Exception as e:
        logger.error(f"Error getting aggregated results: {e}", exc_info=True)
        return None

def get_all_unique_brands():
    """Get all unique brand names"""
    try:
        response = supabase.table('analysis_sessions').select('brand_name').execute()
        brands = list(set(row['brand_name'] for row in response.data))
        return sorted(brands)
    except Exception as e:
        logger.error(f"Error getting unique brands: {str(e)}")
        return []

def get_recent_sessions_by_brand(brand_name: str, limit: int = 20):
    """Get recent sessions for a specific brand"""
    try:
        response = supabase.table('analysis_sessions').select(
            'session_id, brand_name, product_name, website_url, timestamp'
        ).eq('brand_name', brand_name).order('timestamp', desc=True).limit(limit).execute()
        
        return response.data
    except Exception as e:
        logger.error(f"Error getting recent sessions by brand: {str(e)}")
        return []

def get_saved_prompts_for_analysis(session_id: str):
    """Get saved prompts for a specific session"""
    try:
        response = supabase.table('llm_responses').select('prompt_text').eq('session_id', session_id).order('timestamp').execute()
        
        # Get unique prompts
        prompts = list(set(row['prompt_text'] for row in response.data))
        return prompts
    except Exception as e:
        logger.error(f"Error getting saved prompts for analysis: {str(e)}")
        return []

def get_visibility_history_for_same_prompts(brand_name: str, product_name: str, prompts: list):
    """Get mention-based visibility history for the same set of prompts over time"""
    try:
        if not prompts or not brand_name:
            logger.warning("No prompts or brand_name provided for same prompts history")
            return []
        
        # Get all sessions for this brand
        sessions_response = supabase.table('analysis_sessions').select(
            'session_id, timestamp'
        ).eq('brand_name', brand_name).order('timestamp').execute()
        
        sessions = sessions_response.data
        
        if not sessions:
            return []
        
        chart_data = []
        
        for session in sessions:
            session_id = session['session_id']
            
            # Get LLM responses for this session that match our prompts
            responses_response = supabase.table('llm_responses').select('prompt_id').eq('session_id', session_id).in_('prompt_text', prompts).execute()
            
            matching_prompt_ids = [r['prompt_id'] for r in responses_response.data]
            
            if not matching_prompt_ids:
                continue
            
            # Get scoring results for these prompts (excluding SUMMARY)
            scores_response = supabase.table('scoring_results').select(
                'brand_mention_score'
            ).eq('session_id', session_id).in_('prompt_id', matching_prompt_ids).neq('llm_name', 'SUMMARY').execute()
            
            scoring_results = scores_response.data
            
            total_prompts = len(scoring_results)
            mentions = sum(1 for s in scoring_results if s.get('brand_mention_score', 0) > 0)
            
            visibility = (mentions / total_prompts * 100) if total_prompts > 0 else 0
            
            timestamp = session['timestamp']
            if 'T' in timestamp:
                date_display = timestamp.split('T')[0]
                time_display = timestamp.split('T')[1][:5]
            else:
                date_display = timestamp.split(' ')[0]
                time_display = timestamp.split(' ')[1][:5] if ' ' in timestamp else '00:00'
            
            chart_data.append({
                'date': f"{date_display} {time_display}",
                'visibility': round(visibility, 2),
                'timestamp': timestamp,
                'session_id': session_id
            })
        
        logger.info(f"✅ Found {len(chart_data)} session points for same prompts history (brand: {brand_name})")
        return chart_data
        
    except Exception as e:
        logger.error(f"Error in get_visibility_history_for_same_prompts: {str(e)}", exc_info=True)
        return []

def get_product_specific_visibility_history(brand_name: str, product_name: str):
    """Returns visibility history for brand+product combinations across all analyses"""
    try:
        # Get sessions for brand+product
        sessions_response = supabase.table('analysis_sessions').select(
            'session_id, timestamp'
        ).eq('brand_name', brand_name).eq('product_name', product_name).order('timestamp').execute()
        
        sessions = sessions_response.data
        
        history = {}
        
        for session in sessions:
            session_id = session['session_id']
            
            # Get average visibility for this session
            scores_response = supabase.table('scoring_results').select(
                'normalized_visibility'
            ).eq('session_id', session_id).execute()
            
            scoring_results = scores_response.data
            
            if scoring_results:
                avg_visibility = sum(s['normalized_visibility'] for s in scoring_results) / len(scoring_results)
                
                timestamp = session['timestamp']
                date = timestamp.split('T')[0] if 'T' in timestamp else timestamp.split(' ')[0]
                
                if date not in history:
                    history[date] = []
                history[date].append(avg_visibility)
        
        chart_data = [
            {
                'date': date,
                'visibility': round(sum(scores) / len(scores), 2),
                'timestamp': date
            }
            for date, scores in sorted(history.items())
        ]
        
        return chart_data
        
    except Exception as e:
        logger.error(f"Error getting product visibility history: {str(e)}")
        return []

def get_recent_sessions(limit=10):
    """Get recent sessions"""
    try:
        response = supabase.table('analysis_sessions').select(
            'session_id, brand_name, timestamp, product_name, website_url'
        ).order('timestamp', desc=True).limit(limit).execute()
        
        return response.data
    except Exception as e:
        logger.error(f"Error getting recent sessions: {str(e)}")
        return []

def save_cohorts(session_id: str, cohorts: List[Dict]) -> List[int]:
    """Save cohorts to database and return cohort IDs"""
    try:
        # ✅ VERIFY session exists first
        session_check = supabase.table('analysis_sessions').select('session_id').eq('session_id', session_id).execute()
        if not session_check.data:
            logger.error(f"❌ Session {session_id} does NOT exist in database. Cannot save cohorts!")
            raise Exception(f"Session {session_id} must be saved to database before creating cohorts")
        
        timestamp = datetime.now().isoformat()
        cohort_ids = []
        
        for idx, cohort in enumerate(cohorts):
            data = {
                'session_id': session_id,
                'cohort_name': cohort['name'],
                'cohort_description': cohort.get('description', ''),
                'prompt_count': cohort.get('prompt_count', 3),
                'cohort_order': idx,
                'timestamp': timestamp
            }
            
            response = supabase.table('cohorts').insert(data).execute()
            if response.data:
                cohort_ids.append(response.data[0]['id'])
        
        logger.info(f"✅ Saved {len(cohorts)} cohorts for session {session_id}")
        return cohort_ids
        
    except Exception as e:
        logger.error(f"Error saving cohorts: {str(e)}")
        logger.error(f"  Session ID: {session_id}")
        logger.error(f"  Cohort count: {len(cohorts) if cohorts else 0}")
        raise


def save_prompts_with_cohorts(session_id: str, cohort_prompts: List[Dict]):
    """Save prompts mapped to their cohorts"""
    try:
        timestamp = datetime.now().isoformat()
        
        all_data = []
        prompt_index = 0
        
        for cohort_data in cohort_prompts:
            cohort_id = cohort_data['cohort_id']
            prompts = cohort_data['prompts']
            
            for prompt_text in prompts:
                all_data.append({
                    'session_id': session_id,
                    'cohort_id': cohort_id,
                    'prompt_text': prompt_text,
                    'prompt_index': prompt_index,
                    'selected': False,
                    'timestamp': timestamp
                })
                prompt_index += 1
        
        if all_data:
            supabase.table('prompts_cohort_mapping').insert(all_data).execute()
        
        logger.info(f"✅ Saved {prompt_index} prompts with cohort mappings for session {session_id}")
        
    except Exception as e:
        logger.error(f"Error saving prompts with cohorts: {str(e)}")
        raise

def get_cohorts_for_session(session_id: str) -> List[Dict]:
    """Retrieve cohorts and their prompts for a session"""
    try:
        # Get cohorts
        cohorts_response = supabase.table('cohorts').select('*').eq('session_id', session_id).order('cohort_order').execute()
        
        cohorts = []
        for cohort_row in cohorts_response.data:
            cohort_id = cohort_row['id']
            
            # Get prompts for this cohort
            prompts_response = supabase.table('prompts_cohort_mapping').select(
                'prompt_text, prompt_index, selected'
            ).eq('cohort_id', cohort_id).order('prompt_index').execute()
            
            prompts = prompts_response.data
            
            cohorts.append({
                'id': cohort_id,
                'name': cohort_row['cohort_name'],
                'description': cohort_row['cohort_description'],
                'prompt_count': len(prompts),
                'prompts': prompts
            })
        
        return cohorts
        
    except Exception as e:
        logger.error(f"Error retrieving cohorts: {str(e)}")
        return []

def update_prompt_selection(session_id: str, prompt_indices: List[int], selected: bool = True):
    """Mark specific prompts as selected/unselected"""
    try:
        supabase.table('prompts_cohort_mapping').update({
            'selected': selected
        }).eq('session_id', session_id).in_('prompt_index', prompt_indices).execute()
        
        logger.info(f"✅ Updated selection for {len(prompt_indices)} prompts")
        
    except Exception as e:
        logger.error(f"Error updating prompt selection: {str(e)}")
        raise

def save_custom_cohort(session_id: str, cohort_name: str, cohort_description: str, cohort_order: int) -> int:
    """Save a custom user-created cohort"""
    try:
        timestamp = datetime.now().isoformat()
        
        data = {
            'session_id': session_id,
            'cohort_name': cohort_name,
            'cohort_description': cohort_description,
            'prompt_count': 5,
            'cohort_order': cohort_order,
            'timestamp': timestamp
        }
        
        response = supabase.table('cohorts').insert(data).execute()
        
        if response.data:
            cohort_id = response.data[0]['id']
            logger.info(f"✅ Saved custom cohort: {cohort_name} (ID: {cohort_id})")
            return cohort_id
        return -1
        
    except Exception as e:
        logger.error(f"Error saving custom cohort: {str(e)}")
        return -1

def save_custom_prompts(session_id: str, cohort_id: int, prompts: List[str], start_index: int = 0):
    """Save custom user-entered prompts for a cohort"""
    try:
        timestamp = datetime.now().isoformat()
        
        data = [
            {
                'session_id': session_id,
                'cohort_id': cohort_id,
                'prompt_text': prompt_text,
                'prompt_index': start_index + idx,
                'selected': True,
                'timestamp': timestamp
            }
            for idx, prompt_text in enumerate(prompts)
        ]
        
        supabase.table('prompts_cohort_mapping').insert(data).execute()
        logger.info(f"✅ Saved {len(prompts)} custom prompts for cohort {cohort_id}")
        
    except Exception as e:
        logger.error(f"Error saving custom prompts: {str(e)}")
        raise

def get_prompt_count_for_cohort(session_id: str, cohort_id: int) -> int:
    """Get the count of selected prompts for a specific cohort"""
    try:
        response = supabase.table('prompts_cohort_mapping').select(
            'id', count='exact'
        ).eq('session_id', session_id).eq('cohort_id', cohort_id).eq('selected', True).execute()
        
        return response.count if response.count else 0
        
    except Exception as e:
        logger.error(f"Error getting prompt count: {str(e)}")
        return 0

def update_cohort_selection(session_id: str, cohort_id: int, selected: bool):
    """Mark a cohort as selected/deselected"""
    try:
        if not selected:
            supabase.table('prompts_cohort_mapping').update({
                'selected': False
            }).eq('session_id', session_id).eq('cohort_id', cohort_id).execute()
        
        logger.info(f"✅ Updated cohort {cohort_id} selection: {selected}")
        
    except Exception as e:
        logger.error(f"Error updating cohort selection: {str(e)}")
        raise

def get_selected_cohort_count(session_id: str) -> int:
    """Get count of cohorts that have at least one selected prompt"""
    try:
        response = supabase.table('prompts_cohort_mapping').select(
            'cohort_id'
        ).eq('session_id', session_id).eq('selected', True).execute()
        
        unique_cohorts = set(row['cohort_id'] for row in response.data)
        return len(unique_cohorts)
        
    except Exception as e:
        logger.error(f"Error getting selected cohort count: {str(e)}")
        return 0

def get_selected_prompts(session_id: str) -> List[str]:
    """Get list of selected prompt texts for execution"""
    try:
        response = supabase.table('prompts_cohort_mapping').select(
            'prompt_text'
        ).eq('session_id', session_id).eq('selected', True).order('prompt_index').execute()
        
        return [row['prompt_text'] for row in response.data]
        
    except Exception as e:
        logger.error(f"Error retrieving selected prompts: {str(e)}")
        return []

# Initialize database on module import
init_database()