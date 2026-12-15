"""Skill taxonomy + extraction (no AI). Used for job skills (extracted once per job, shared by all users),
CV skills, market gap analysis and the learning plan.

Add skills freely: canonical name -> list of aliases (all lowercase). Matching is whole-word."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

TAXONOMY: dict[str, list[str]] = {
    # ---------- languages & frameworks
    "python": ["python"], "java": ["java"], "c#": ["c#", "csharp", "c sharp"], "c++": ["c++", "cpp"],
    "javascript": ["javascript", "js", "ecmascript"], "typescript": ["typescript"], "go": ["golang"],
    "php": ["php"], "ruby": ["ruby", "rails", "ruby on rails"], "kotlin": ["kotlin"], "swift": ["swift"],
    "rust": ["rust"], "scala": ["scala"], "r language": ["r programming", "rstudio"], "bash": ["bash", "shell scripting"],
    "powershell": ["powershell"], ".net": [".net", "dotnet", ".net core", ".net framework"],
    "asp.net": ["asp.net", "asp.net core", "asp.net mvc"], "react": ["react", "reactjs", "react.js"],
    "angular": ["angular", "angularjs"], "vue": ["vue", "vuejs", "vue.js"], "node.js": ["node.js", "nodejs", "node"],
    "django": ["django"], "flask": ["flask"], "fastapi": ["fastapi"], "spring": ["spring boot", "spring framework"],
    "laravel": ["laravel"], "flutter": ["flutter"], "react native": ["react native"], "html/css": ["html", "css", "html5", "css3"],
    "graphql": ["graphql"], "rest api": ["rest", "restful", "rest api", "web api", "web services"],
    "microservices": ["microservices", "micro-services"], "soap": ["soap"],
    # ---------- data
    "sql": ["sql"], "sql server": ["sql server", "mssql", "ms sql", "t-sql", "tsql"], "oracle": ["oracle", "pl/sql", "plsql"],
    "postgresql": ["postgresql", "postgres"], "mysql": ["mysql", "mariadb"], "mongodb": ["mongodb", "mongo"],
    "redis": ["redis"], "elasticsearch": ["elasticsearch", "elastic stack", "elk"], "kafka": ["kafka"],
    "spark": ["spark", "pyspark"], "hadoop": ["hadoop"], "airflow": ["airflow"], "dbt": ["dbt"], "snowflake": ["snowflake"],
    "databricks": ["databricks"], "etl": ["etl", "elt", "data pipelines"], "data warehousing": ["data warehouse", "data warehousing"],
    "power bi": ["power bi", "powerbi"], "tableau": ["tableau"], "excel": ["excel", "advanced excel"],
    "data analysis": ["data analysis", "data analytics"], "statistics": ["statistics", "statistical analysis"],
    "machine learning": ["machine learning", "ml"], "deep learning": ["deep learning", "neural networks"],
    "artificial intelligence": ["artificial intelligence", "ai"], "llm": ["llm", "llms", "large language models", "generative ai", "genai"],
    "nlp": ["nlp", "natural language processing"], "computer vision": ["computer vision", "opencv"],
    "pytorch": ["pytorch"], "tensorflow": ["tensorflow", "keras"], "pandas": ["pandas"],
    # ---------- cloud & devops
    "aws": ["aws", "amazon web services", "ec2", "s3", "lambda"], "azure": ["azure", "microsoft azure"],
    "gcp": ["gcp", "google cloud"], "docker": ["docker", "containers"], "kubernetes": ["kubernetes", "k8s", "aks", "eks", "gke"],
    "terraform": ["terraform"], "ansible": ["ansible"], "ci/cd": ["ci/cd", "cicd", "continuous integration", "continuous delivery"],
    "jenkins": ["jenkins"], "github actions": ["github actions"], "azure devops": ["azure devops", "tfs"], "gitlab": ["gitlab"],
    "git": ["git", "github", "version control"], "devops": ["devops"], "sre": ["sre", "site reliability"],
    "prometheus": ["prometheus"], "grafana": ["grafana"], "monitoring": ["monitoring", "observability"],
    "linux": ["linux", "unix", "red hat", "rhel", "ubuntu"], "windows server": ["windows server"],
    "vmware": ["vmware", "vsphere", "esxi"], "virtualization": ["virtualization", "hyper-v"],
    "cloud": ["cloud computing", "cloud migration"],
    # ---------- infrastructure, network & security
    "networking": ["networking", "tcp/ip", "lan", "wan", "routing", "switching"], "cisco": ["cisco", "ccna", "ccnp"],
    "firewalls": ["firewall", "firewalls", "fortinet", "fortigate", "palo alto"], "sd-wan": ["sd-wan"],
    "active directory": ["active directory", "ad ds", "entra id", "azure ad"], "microsoft 365": ["microsoft 365", "office 365", "m365", "exchange online", "intune"],
    "cybersecurity": ["cybersecurity", "cyber security", "information security", "infosec"], "siem": ["siem", "splunk", "qradar", "sentinel"],
    "iso 27001": ["iso 27001", "iso/iec 27001"], "nist": ["nist"], "penetration testing": ["penetration testing", "pentest", "pentesting"],
    "iam": ["iam", "identity and access management"], "backup & dr": ["backup", "disaster recovery", "business continuity"],
    "data center": ["data center", "datacenter"], "storage": ["san", "nas", "storage"],
    # ---------- IT service management & enterprise apps
    "itil": ["itil"], "itsm": ["itsm", "it service management"], "servicenow": ["servicenow"], "jira": ["jira"],
    "sap": ["sap", "s/4hana", "sap erp"], "erp": ["erp"], "crm": ["crm"], "salesforce": ["salesforce"],
    "dynamics 365": ["dynamics 365", "dynamics crm", "dynamics ax"], "sharepoint": ["sharepoint"],
    "power platform": ["power platform", "power apps", "power automate"], "edi": ["edi", "edifact", "x12"],
    "it operations": ["it operations"], "service desk": ["service desk", "help desk", "helpdesk"],
    "vendor management": ["vendor management", "supplier management"], "it governance": ["it governance", "cobit"],
    # ---------- ports, logistics & automation
    "navis n4": ["navis", "n4", "navis n4"], "sparcs": ["sparcs"], "terminal operating system": ["terminal operating system", "tos"],
    "rtls": ["rtls"], "ocr gates": ["ocr", "autogate", "auto gate"], "ecs": ["equipment control system"],
    "port operations": ["port operations", "terminal operations", "container terminal"], "logistics": ["logistics", "supply chain"],
    "wms": ["wms", "warehouse management"], "tms": ["transport management system"], "plc": ["plc", "plcs"], "scada": ["scada"],
    "iot": ["iot", "internet of things"], "rfid": ["rfid"], "gps tracking": ["gps", "telematics"], "automation": ["automation"],
    "robotic process automation": ["rpa", "uipath", "robotic process automation"],
    # ---------- methods & management
    "project management": ["project management"], "pmp": ["pmp"], "prince2": ["prince2"], "agile": ["agile"], "scrum": ["scrum", "scrum master"],
    "kanban": ["kanban"], "stakeholder management": ["stakeholder management"], "team leadership": ["team leadership", "people management", "leading teams"],
    "budgeting": ["budgeting", "budget management", "opex", "capex"], "change management": ["change management"],
    "digital transformation": ["digital transformation"], "business analysis": ["business analysis", "requirements gathering"],
    "product management": ["product management", "product owner"], "risk management": ["risk management"],
    "qa testing": ["qa", "quality assurance", "software testing"], "test automation": ["test automation", "selenium", "cypress", "playwright"],
    "ui/ux": ["ui/ux", "ux design", "ui design", "figma"], "technical writing": ["technical writing", "documentation"],
    # ---------- languages (spoken)
    "arabic": ["arabic"], "english": ["english"], "french": ["french"], "german": ["german"],
}

SPOKEN = {"arabic", "english", "french", "german"}
# Too generic to count as a market "gap" on their own
NOT_GAPS = SPOKEN | {"sql", "automation", "monitoring", "cloud", "documentation", "logistics", "excel"}


@lru_cache(maxsize=1)
def _patterns() -> list[tuple[str, re.Pattern]]:
    out = []
    for canon, aliases in TAXONOMY.items():
        alts = "|".join(re.escape(a) for a in sorted(set(aliases + [canon]), key=len, reverse=True))
        out.append((canon, re.compile(rf"(?<![\w+#.])(?:{alts})(?![\w+#])", re.I)))
    return out


def extract_skills(text: str) -> list[str]:
    text = text or ""
    return [canon for canon, pat in _patterns() if pat.search(text)]


def canonical(skill: str) -> str:
    s = (skill or "").strip().lower()
    if s in TAXONOMY:
        return s
    for canon, aliases in TAXONOMY.items():
        if s in aliases:
            return canon
    found = extract_skills(s)
    return found[0] if len(found) == 1 else s


def user_skill_set(profile: dict) -> set[str]:
    return {canonical(s) for s in (profile.get("skills") or []) if s}


# ---------- learning resources ----------
LEARNING_FILE = Path(__file__).with_name("learning.yaml")


@lru_cache(maxsize=1)
def _learning() -> dict:
    if LEARNING_FILE.exists():
        return yaml.safe_load(LEARNING_FILE.read_text(encoding="utf-8")) or {}
    return {}


def resources_for(skill: str) -> list[dict]:
    """Curated free resources if we have them, otherwise reliable search links."""
    curated = _learning().get(skill) or []
    from urllib.parse import quote_plus
    q = quote_plus(skill)
    search = [
        {"title": f"Microsoft Learn: {skill}", "url": f"https://learn.microsoft.com/en-us/search/?terms={q}", "kind": "search"},
        {"title": f"freeCodeCamp articles: {skill}", "url": f"https://www.freecodecamp.org/news/search/?query={q}", "kind": "search"},
        {"title": f"YouTube tutorials: {skill}", "url": f"https://www.youtube.com/results?search_query={q}+tutorial", "kind": "search"},
    ]
    return curated + (search if len(curated) < 2 else search[:1])


SPECIAL = {"c#": "C#", "c++": "C++", ".net": ".NET", "asp.net": "ASP.NET", "node.js": "Node.js", "sql server": "SQL Server",
           "postgresql": "PostgreSQL", "mysql": "MySQL", "mongodb": "MongoDB", "graphql": "GraphQL", "javascript": "JavaScript",
           "typescript": "TypeScript", "power bi": "Power BI", "devops": "DevOps", "ci/cd": "CI/CD", "github actions": "GitHub Actions",
           "gitlab": "GitLab", "navis n4": "Navis N4", "ocr gates": "OCR gates", "iot": "IoT", "ui/ux": "UI/UX", "html/css": "HTML/CSS",
           "rest api": "REST API", "llm": "LLMs", "nlp": "NLP", "sap": "SAP", "itil": "ITIL", "itsm": "ITSM", "erp": "ERP", "crm": "CRM"}


def pretty(skill: str) -> str:
    """Display form for a canonical skill name (c# -> C#, aws -> AWS, kubernetes -> Kubernetes)."""
    s = (skill or "").strip()
    if s in SPECIAL:
        return SPECIAL[s]
    if len(s) <= 4 and s.isalpha():
        return s.upper()
    return s[:1].upper() + s[1:]
