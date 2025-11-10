import streamlit as st
import json
from datetime import datetime
import re
from pathlib import Path
import csv
try:
    import pandas as pd
except Exception:
    pd = None

# Configure the page
st.set_page_config(
    page_title="AI Courtroom Assistant",
    page_icon="⚖️",
    layout="wide"
)

# Indian Laws Database
INDIAN_LAWS = {
    "criminal": {
        "IPC Section 302": "Murder - Punishment for murder",
        "IPC Section 304": "Culpable homicide not amounting to murder",
        "IPC Section 307": "Attempt to murder",
        "IPC Section 376": "Rape",
        "IPC Section 420": "Cheating and dishonestly inducing delivery of property",
        "IPC Section 498A": "Cruelty by husband or relatives of husband",
        "IPC Section 120B": "Criminal conspiracy",
        "IPC Section 379": "Theft",
        "IPC Section 406": "Criminal breach of trust",
        "IPC Section 506": "Criminal intimidation",
    },
    "civil": {
        "CPC Order 7 Rule 11": "Rejection of plaint",
        "CPC Section 9": "Courts to try all civil suits unless barred",
        "CPC Order 39 Rule 1 & 2": "Temporary injunctions",
        "Specific Relief Act Section 12": "Specific performance of contract",
        "Transfer of Property Act Section 53A": "Part performance",
        "Contract Act Section 73": "Compensation for loss or damage caused by breach of contract",
    },
    "corporate": {
        "Companies Act 2013 Section 7": "Incorporation of company",
        "Companies Act Section 96": "Annual general meeting",
        "Companies Act Section 149": "Company to have Board of Directors",
        "Companies Act Section 166": "Duties of directors",
        "Companies Act Section 447": "Punishment for fraud",
        "SEBI Act 1992": "Securities and Exchange Board of India regulations",
    },
    "labour": {
        "Industrial Disputes Act 1947": "Settlement of industrial disputes",
        "Minimum Wages Act 1948": "Fixation of minimum wages",
        "Payment of Gratuity Act 1972": "Payment of gratuity",
        "Employees Provident Fund Act 1952": "Provident fund for employees",
        "Factories Act 1948": "Health, safety, welfare of workers",
    },
    "property": {
        "Transfer of Property Act 1882": "Transfer of immovable property",
        "Indian Easements Act 1882": "Easement rights",
        "Registration Act 1908": "Registration of documents",
        "RERA 2016": "Real Estate Regulation and Development Act",
        "Land Acquisition Act 2013": "Right to Fair Compensation and Transparency",
    },
    "constitutional": {
        "Article 14": "Equality before law",
        "Article 19": "Protection of certain rights regarding freedom of speech",
        "Article 21": "Protection of life and personal liberty",
        "Article 32": "Right to Constitutional Remedies",
        "Article 226": "Power of High Courts to issue writs",
    }
}

# Attempt to load a law QA database from CSV (legal_qa_combined.csv) if present.
# This will populate LAW_DB as a mapping: { source: { reference_or_question: answer, ... }, ... }
LAW_DB = {}


def _load_csv_into_db(csv_path, source_override=None):
    """Load a CSV file into a mapping. Returns dict: { source: { key: answer } }"""
    db = {}
    if not csv_path.exists():
        return db

    try:
        if pd is not None:
            df = pd.read_csv(csv_path)
            # If dataframe has 'source','question','answer' columns use them
            if {'source', 'question', 'answer'}.issubset(df.columns):
                for _, row in df.iterrows():
                    source = str(row.get('source') or 'Unknown').strip()
                    key = str(row.get('reference') or row.get('question') or '').strip()
                    answer = str(row.get('answer') or '').strip()
                    db.setdefault(source, {})[key] = answer
                return db

            # If CSV has Section/Offense/Description style (like ipc_sections.csv)
            if {'Section', 'Offense', 'Description'}.issubset(df.columns):
                source = source_override or csv_path.stem
                for _, row in df.iterrows():
                    section = str(row.get('Section') or '').strip()
                    offense = str(row.get('Offense') or '').strip()
                    description = str(row.get('Description') or '').strip()
                    punishment = str(row.get('Punishment') or '').strip()
                    key = section if section else offense[:80]
                    answer = f"{offense}\n\n{description}\n\nPunishment: {punishment}".strip()
                    db.setdefault(source, {})[key] = answer
                return db

            # Generic fallback: use first two columns as key/value
            for _, row in df.iterrows():
                cols = list(df.columns)
                key = str(row.get(cols[0]) or '').strip()
                val = str(row.get(cols[1]) or '').strip() if len(cols) > 1 else ''
                source = source_override or csv_path.stem
                db.setdefault(source, {})[key] = val
            return db

        # Fallback to csv module
        with open(csv_path, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            # detect columns
            cols = reader.fieldnames or []
            if {'source', 'question', 'answer'}.issubset(set(cols)):
                for row in reader:
                    source = (row.get('source') or 'Unknown').strip()
                    key = (row.get('reference') or row.get('question') or '').strip()
                    answer = (row.get('answer') or '').strip()
                    db.setdefault(source, {})[key] = answer
                return db

            if {'Section', 'Offense', 'Description'}.issubset(set(cols)):
                source = source_override or csv_path.stem
                for row in reader:
                    section = (row.get('Section') or '').strip()
                    offense = (row.get('Offense') or '').strip()
                    description = (row.get('Description') or '').strip()
                    punishment = (row.get('Punishment') or '').strip()
                    key = section if section else offense[:80]
                    answer = f"{offense}\n\n{description}\n\nPunishment: {punishment}".strip()
                    db.setdefault(source, {})[key] = answer
                return db

            # generic
            source = source_override or csv_path.stem
            for row in reader:
                if not cols:
                    continue
                key = (row.get(cols[0]) or '').strip()
                val = (row.get(cols[1]) or '').strip() if len(cols) > 1 else ''
                db.setdefault(source, {})[key] = val
            return db

    except Exception:
        return {}


def _load_json_qa(json_path, source_override=None):
    """Load a JSON QA file expecting list of {question,answer} objects."""
    db = {}
    if not json_path.exists():
        return db

    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        source = source_override or json_path.stem
        if isinstance(data, list):
            for item in data:
                q = str(item.get('question') or item.get('q') or '').strip()
                a = str(item.get('answer') or item.get('a') or '').strip()
                if q:
                    db.setdefault(source, {})[q] = a
        return db
    except Exception:
        return {}


def load_all_dbs():
    """Load all known dataset files from the project folder into a single LAW_DB mapping."""
    base = Path(__file__).resolve().parent
    combined = {}

    # Primary known files
    files_to_try = [
        base / 'legal_qa_combined.csv',
        base / 'ipc_sections.csv',
        base / 'constitution_qa.json'  # note: path may be nested if folder exists
    ]

    # Also try to find constitution_qa.json even if it's inside a folder
    alt_json = base / 'constitution_qa.json' / 'constitution_qa.json'
    if alt_json.exists():
        files_to_try.append(alt_json)

    for path in files_to_try:
        if not path.exists():
            continue
        if path.suffix.lower() == '.csv':
            part = _load_csv_into_db(path)
        elif path.suffix.lower() == '.json':
            part = _load_json_qa(path)
        else:
            part = {}

        # merge
        for src, mapping in part.items():
            combined.setdefault(src, {}).update(mapping)

    return combined


# Load LAW_DB at startup (merge multiple datasets)
try:
    LAW_DB = load_all_dbs()
except Exception:
    LAW_DB = {}

# Legal keywords for case analysis
LEGAL_KEYWORDS = {
    "criminal": ["murder", "theft", "assault", "robbery", "fraud", "cheating", "rape", "kidnapping", "criminal", "FIR", "police", "arrest"],
    "civil": ["contract", "breach", "damages", "compensation", "suit", "plaintiff", "defendant", "injunction", "specific performance"],
    "corporate": ["company", "director", "shareholder", "incorporation", "dividend", "board meeting", "compliance", "SEBI"],
    "labour": ["employee", "employer", "wages", "termination", "gratuity", "provident fund", "industrial dispute", "strike"],
    "property": ["land", "property", "sale deed", "mortgage", "lease", "easement", "registration", "real estate"],
    "constitutional": ["fundamental rights", "constitution", "writ", "habeas corpus", "mandamus", "liberty", "equality"]
}

def analyze_document(text):
    """Analyze the document and provide a brief summary"""
    text_lower = text.lower()
    
    # Count words and characters
    word_count = len(text.split())
    char_count = len(text)
    
    # Detect case type
    detected_categories = []
    for category, keywords in LEGAL_KEYWORDS.items():
        matches = sum(1 for keyword in keywords if keyword in text_lower)
        if matches > 0:
            detected_categories.append((category, matches))
    
    detected_categories.sort(key=lambda x: x[1], reverse=True)
    
    # Extract potential dates
    date_pattern = r'\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b'
    dates = re.findall(date_pattern, text)
    
    # Extract potential case numbers
    case_pattern = r'\b(?:case|suit|fir|complaint)\s*(?:no\.?|number)?\s*:?\s*(\w+/\d+/\d+)\b'
    case_numbers = re.findall(case_pattern, text_lower)
    
    return {
        "word_count": word_count,
        "char_count": char_count,
        "detected_categories": [cat[0] for cat in detected_categories[:3]],
        "dates_found": dates[:5],
        "case_numbers": case_numbers[:3],
        "primary_category": detected_categories[0][0] if detected_categories else "general"
    }

def suggest_laws(analysis_result, text):
    """Suggest relevant Indian laws based on document analysis"""
    suggested_laws = []
    text_lower = text.lower()
    
    for category in analysis_result["detected_categories"]:
        if category in INDIAN_LAWS:
            laws = INDIAN_LAWS[category]
            for law, description in laws.items():
                # Check if law keywords match document content
                law_keywords = law.lower().split()
                if any(keyword in text_lower for keyword in law_keywords):
                    suggested_laws.append({
                        "law": law,
                        "description": description,
                        "category": category
                    })
            
            # Add top laws from detected category even if not perfect match
            if len(suggested_laws) < 3:
                for law, description in list(laws.items())[:2]:
                    if not any(s["law"] == law for s in suggested_laws):
                        suggested_laws.append({
                            "law": law,
                            "description": description,
                            "category": category
                        })
    
    return suggested_laws[:10]  # Return top 10 suggestions

def chatbot_response(user_message, context):
    """Simple rule-based chatbot for legal queries"""
    message_lower = user_message.lower()

    # First, check for direct section lookup patterns like 'ipc_40', 'IPC 40', 'section 40', etc.
    section_match = re.search(r"\bipc[_\s]?(\d{1,4})\b", user_message, re.IGNORECASE)
    if section_match:
        sec_num = section_match.group(1)
        # Build a strict regex that matches whole-token section references (prevents '40' matching '400')
        pattern = re.compile(rf"\bipc[_\s]?{re.escape(sec_num)}\b", re.IGNORECASE)

        # Search LAW_DB (loaded datasets) first using whole-token matching
        if LAW_DB:
            for source, mapping in LAW_DB.items():
                for key, answer in mapping.items():
                    key_lower = str(key)
                    ans_lower = str(answer)
                    if pattern.search(key_lower) or pattern.search(ans_lower):
                        return answer

        # Fallback: search the hardcoded INDIAN_LAWS (keys like 'IPC Section 302') using whole-word digits
        for cat, laws in INDIAN_LAWS.items():
            for law_key, desc in laws.items():
                # find a numeric token in law_key and compare exact numbers
                m = re.search(r"(\d{1,4})", law_key)
                if m and m.group(1) == sec_num:
                    return f"{law_key}: {desc}"

        # If not found, provide a helpful fallback
        return f"I couldn't find a direct entry for IPC section {sec_num} in the local datasets. Could you try 'IPC_{sec_num}' or provide more details?"
    
    # Greetings
    if any(word in message_lower for word in ["hello", "hi", "hey", "greetings"]):
        return "Hello! I'm your AI Courtroom Assistant. I can help you understand legal matters, suggest relevant Indian laws, and answer your questions. How can I assist you today?"
    
    # Help requests
    if any(word in message_lower for word in ["help", "assist", "support"]):
        return "I can help you with:\n- Analyzing legal documents\n- Suggesting relevant Indian laws\n- Answering questions about different legal categories\n- Providing information about IPC, CPC, and other acts\n\nPlease feel free to ask your question!"
    
    # Law queries
    if "ipc" in message_lower or "section" in message_lower:
        if "302" in message_lower:
            return "IPC Section 302 deals with Punishment for Murder. It states that whoever commits murder shall be punished with death or imprisonment for life, and shall also be liable to fine."
        elif "420" in message_lower:
            return "IPC Section 420 deals with Cheating and dishonestly inducing delivery of property. The punishment is imprisonment up to 7 years and fine."
        elif "498a" in message_lower:
            return "IPC Section 498A deals with Cruelty by husband or relatives of husband. It's a cognizable and non-bailable offense with imprisonment up to 3 years and fine."
        else:
            return "I can provide information about IPC sections. Could you specify which section number you'd like to know about?"
    
    # Category-based responses
    for category, keywords in LEGAL_KEYWORDS.items():
        if any(keyword in message_lower for keyword in keywords):
            laws_in_category = INDIAN_LAWS.get(category, {})

            # Try to find laws that directly match words in the user's message
            query_words = set(re.findall(r"\w+", message_lower))
            matched_laws = []
            for law, desc in laws_in_category.items():
                law_text = f"{law} {desc}".lower()
                if any(qw in law_text for qw in query_words):
                    matched_laws.append((law, desc))

            # If we found direct matches (e.g., 'theft' -> IPC Section 379), show them first
            if matched_laws:
                law_list = "\n".join([f"- {law}: {desc}" for law, desc in matched_laws[:5]])
                return f"This appears to be related to {category.upper()} law. Here are relevant laws:\n\n{law_list}\n\nWould you like more specific information?"

            # Fallback: show top laws for the category
            law_list = "\n".join([f"- {law}: {desc}" for law, desc in list(laws_in_category.items())[:3]])
            return f"This appears to be related to {category.upper()} law. Here are some relevant laws:\n\n{law_list}\n\nWould you like more specific information?"
    
    # Default response
    return "I understand you're asking about legal matters. Could you please provide more details or specify which area of law you're interested in (Criminal, Civil, Corporate, Labour, Property, or Constitutional)? You can also upload a document for detailed analysis."

# Initialize session state
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "document_context" not in st.session_state:
    st.session_state.document_context = None

# Header
st.title("⚖️ AI Courtroom Assistant")
st.markdown("*Your intelligent legal companion for Indian law*")

# Best-effort CSS to hide Streamlit Cloud / top-right deploy toolbar and related developer widgets.
# NOTE: This is a best-effort UI tweak and may not work on all hosting environments (Streamlit Cloud overlay
# is controlled by the hosting service and may not be removable). It will, however, hide common toolbar
# elements in local and some hosted deployments.
hide_toolbar_css = """
<style>
/* Hide top-right toolbar / deploy button (best-effort selectors) */
[data-testid="stToolbar"],
[data-testid="toolbar"],
button[title^="Deploy"],
div[title^="Deploy"],
.stToolbar, /* older class fallback */
.css-1lsmgbg /* fallback class name seen in some themes */
{ display: none !important; }

/* Also hide the small floating developer menu if present */
div[role="menu"][aria-label] { display: none !important; }
</style>
"""
st.markdown(hide_toolbar_css, unsafe_allow_html=True)

# Sidebar
with st.sidebar:
    st.header("📋 Navigation")
    page = st.radio("Select Function:", ["Document Analysis", "Law Database", "Chatbot"])
    
    st.markdown("---")
    st.markdown("### About")
    st.info("This AI assistant helps with legal document analysis, suggests relevant Indian laws, and answers legal queries.")
    
    st.markdown("### Legal Categories")
    st.markdown("""
    - Criminal Law (IPC)
    - Civil Procedure (CPC)
    - Corporate Law
    - Labour Law
    - Property Law
    - Constitutional Law
    """)

# Main content based on page selection
if page == "Document Analysis":
    st.header("📄 Document Analysis")
    
    # File upload
    uploaded_file = st.file_uploader("Upload Legal Document", type=["txt", "pdf", "docx"])
    
    # Text input as alternative
    st.markdown("**Or paste your document text below:**")
    document_text = st.text_area("Document Text", height=200, placeholder="Paste your legal document here...")
    
    if st.button("Analyze Document", type="primary"):
        text_to_analyze = ""
        
        if uploaded_file:
            # Read file content
            if uploaded_file.type == "text/plain":
                text_to_analyze = uploaded_file.read().decode("utf-8")
            else:
                st.warning("For PDF/DOCX files, please install required libraries (PyPDF2, python-docx). Using text input instead.")
                text_to_analyze = document_text
        elif document_text:
            text_to_analyze = document_text
        else:
            st.error("Please upload a file or paste text to analyze.")
        
        if text_to_analyze:
            with st.spinner("Analyzing document..."):
                # Analyze document
                analysis = analyze_document(text_to_analyze)
                st.session_state.document_context = text_to_analyze
                
                # Display analysis
                st.success("✅ Analysis Complete!")
                
                col1, col2 = st.columns(2)
                
                with col1:
                    st.subheader("📊 Document Statistics")
                    st.metric("Word Count", analysis["word_count"])
                    st.metric("Character Count", analysis["char_count"])
                    
                    if analysis["dates_found"]:
                        st.write("**Dates Found:**")
                        for date in analysis["dates_found"]:
                            st.write(f"- {date}")
                    
                    if analysis["case_numbers"]:
                        st.write("**Case Numbers:**")
                        for case in analysis["case_numbers"]:
                            st.write(f"- {case}")
                
                with col2:
                    st.subheader("🏛️ Case Classification")
                    st.write("**Detected Categories:**")
                    for i, category in enumerate(analysis["detected_categories"], 1):
                        st.write(f"{i}. {category.upper()}")
                    
                    st.write(f"**Primary Category:** {analysis['primary_category'].upper()}")
                
                # Suggest laws
                st.markdown("---")
                st.subheader("⚖️ Suggested Indian Laws")
                
                suggested_laws = suggest_laws(analysis, text_to_analyze)
                
                if suggested_laws:
                    for law in suggested_laws:
                        with st.expander(f"📌 {law['law']} - [{law['category'].upper()}]"):
                            st.write(f"**Description:** {law['description']}")
                else:
                    st.info("No specific laws suggested. Please consult with a legal expert for detailed advice.")
                
                # Document Brief
                st.markdown("---")
                st.subheader("📝 Document Brief")
                st.write(f"""
                This document appears to be primarily related to **{analysis['primary_category'].upper()} law**.
                The document contains **{analysis['word_count']} words** and has been classified under the following legal categories:
                {', '.join([cat.upper() for cat in analysis['detected_categories']])}.
                
                Based on the content analysis, {len(suggested_laws)} relevant Indian laws have been suggested for your reference.
                Please review the suggested laws and consult with a qualified legal professional for specific legal advice.
                """)

elif page == "Law Database":
    st.header("📚 Indian Laws Database")
    
    search_term = st.text_input("🔍 Search for a law, section, or keyword:")

    # If LAW_DB (CSV) is loaded prefer its sources for filtering, otherwise fall back to INDIAN_LAWS categories
    if LAW_DB:
        filter_choices = ["All"] + list(LAW_DB.keys())
        category_filter = st.selectbox("Filter by Source:", filter_choices)
    else:
        filter_choices = ["All"] + list(INDIAN_LAWS.keys())
        category_filter = st.selectbox("Filter by Category:", filter_choices)
    
    st.markdown("---")
    
    # Display laws: use LAW_DB if available, otherwise use INDIAN_LAWS
    sources = LAW_DB if LAW_DB else INDIAN_LAWS

    for source, laws in sources.items():
        if category_filter != "All" and category_filter != source:
            continue

        st.subheader(f"🏛️ {source.upper()} LAW")

        # laws may be a mapping of title/reference -> description/answer
        if isinstance(laws, dict):
            # Special case: group constitution QA by Article if the source looks like constitution
            if 'constitution' in source.lower():
                # Group by Article number found in the question text
                articles = {}
                for q, a in laws.items():
                    q_str = str(q)
                    a_str = str(a)
                    m = re.search(r"\bArticle\s+(\d+)\b", q_str, re.IGNORECASE)
                    if not m:
                        m = re.search(r"\barticle\s+(\d+)\b", a_str, re.IGNORECASE)
                    article_key = f"Article {m.group(1)}" if m else "General"
                    articles.setdefault(article_key, []).append((q_str, a_str))

                # Keep 'General' entries behind the scenes (do not render them in the UI)
                general_entries = articles.pop('General', []) if 'General' in articles else []

                # Display grouped articles (excluding 'General')
                for art in sorted(articles.keys(), key=lambda x: (x != 'General', x)):
                    st.subheader(art)
                    for q_str, a_str in articles[art]:
                        if search_term and search_term.lower() not in q_str.lower() and search_term.lower() not in a_str.lower():
                            continue
                        with st.expander(f"📖 {q_str}"):
                            st.write(a_str)
            else:
                for title, description in laws.items():
                    title_str = str(title)
                    desc_str = str(description)
                    if search_term and search_term.lower() not in title_str.lower() and search_term.lower() not in desc_str.lower():
                        continue

                    with st.expander(f"📖 {title_str}"):
                        st.write(desc_str)
        else:
            # If the structure is unexpected, just print it
            st.write(laws)

        st.markdown("---")

elif page == "Chatbot":
    st.header("💬 Legal Chatbot")
    st.write("Ask me anything about Indian laws, legal procedures, or get clarification on legal matters.")
    
    # Display chat history
    chat_container = st.container()
    
    with chat_container:
        for chat in st.session_state.chat_history:
            if chat["role"] == "user":
                st.markdown(f"**🧑 You:** {chat['message']}")
            else:
                st.markdown(f"**🤖 Assistant:** {chat['message']}")
            st.markdown("---")
    
    # Chat input
    user_input = st.text_input("Your question:", key="user_input", placeholder="Ask about laws, sections, or legal procedures...")
    
    col1, col2 = st.columns([1, 5])
    with col1:
        send_button = st.button("Send", type="primary")
    with col2:
        if st.button("Clear Chat"):
            st.session_state.chat_history = []
            st.rerun()
    
    if send_button and user_input:
        # Add user message to history
        st.session_state.chat_history.append({
            "role": "user",
            "message": user_input,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
        
        # Generate response
        response = chatbot_response(user_input, st.session_state.document_context)
        
        # Add assistant response to history
        st.session_state.chat_history.append({
            "role": "assistant",
            "message": response,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
        
        st.rerun()

# Footer
st.markdown("---")
st.markdown("""
<div style='text-align: center; color: #666;'>
    <p>⚠️ <strong>Disclaimer:</strong> This is an AI assistant for educational and informational purposes only. 
    Always consult with a qualified legal professional for actual legal advice.</p>
</div>
""", unsafe_allow_html=True)
