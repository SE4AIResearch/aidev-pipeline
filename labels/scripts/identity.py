"""Identity resolution shared by fetch_commits.py and classify.py.
Nothing here decides 'human' from a missing match. An identity is one of:
  agent:<Name>   a coding agent resolved from a validated login or exact email mapping
  automation     known non-AI automation (dependabot, github-actions, localization accounts, ...)
  human_account  GitHub account of type User that is neither a mapped agent nor known automation
  account        any other account that is neither a mapped agent nor known automation (account type unknown)
  unresolved     no account and no mapped email: authorship cannot be established
Optional --overrides identity_map.json  {"agents": {"login": "Agent"}, "automation": ["login", ...]} adds validated mappings.
"""
import json, re

# login (lower-case, without [bot]) -> canonical agent. 'needs_bot' logins are ambiguous words: only accepted for a Bot account / [bot] login / exact agent email.
AGENT_LOGIN = {
    'copilot-swe-agent': 'Copilot', 'copilot': 'Copilot', 'github-copilot': 'Copilot',
    'devin-ai-integration': 'Devin', 'devin': 'Devin',
    'cursoragent': 'Cursor', 'cursor': 'Cursor',
    'claude': 'Claude_Code',
    'chatgpt-codex-connector': 'OpenAI_Codex', 'codex': 'OpenAI_Codex',
    'google-labs-jules': 'Jules', 'jules': 'Jules',
    'codegen-sh': 'Codegen', 'sweep-ai': 'Sweep', 'factory-droid': 'Factory', 'openhands-agent': 'OpenHands',
    'amazon-q-developer': 'Amazon_Q', 'wildcard-ai-integration': 'Wildcard', 'superninja-app': 'SuperNinja',
    'gru-agent': 'Gru', 'roomote': 'Roomote', 'aider': 'Aider',
}
NEEDS_BOT = {'copilot', 'cursor', 'claude', 'codex', 'devin', 'jules', 'aider'}
AGENT_EMAIL = [
    (re.compile(r'^\d+\+copilot@users\.noreply\.github\.com$|^copilot@github\.com$', re.I), 'Copilot'),
    (re.compile(r'^\d+\+copilot-swe-agent\[bot\]@users\.noreply\.github\.com$', re.I), 'Copilot'),
    (re.compile(r'^\d*\+?devin-ai-integration\[bot\]@users\.noreply\.github\.com$', re.I), 'Devin'),
    (re.compile(r'^cursoragent@cursor\.com$', re.I), 'Cursor'),
    (re.compile(r'^noreply@anthropic\.com$', re.I), 'Claude_Code'),
    (re.compile(r'^noreply@openai\.com$|^\d+\+chatgpt-codex-connector\[bot\]@users\.noreply\.github\.com$', re.I), 'OpenAI_Codex'),
    (re.compile(r'^\d+\+google-labs-jules\[bot\]@users\.noreply\.github\.com$', re.I), 'Jules'),
]
AUTO_LOGIN = {  # explicit list of known non-AI automation / localisation / CI accounts
    'dependabot', 'renovate', 'renovate-bot', 'github-actions', 'actions-user', 'dotnet-maestro', 'pre-commit-ci', 'mintlify',
    'azure-pipelines', 'calcom-bot', 'docs-bot', 'liam-changeset', 'allcontributors', 'snyk-bot', 'greenkeeper', 'imgbot',
    'lingo-dev', 'lingodotdev', 'co-op-translator', 'weblate', 'crowdin-bot', 'transifex-integration', 'semantic-release-bot',
    'release-please', 'boxmoji', 'copybara-service', 'k8s-ci-robot', 'codecov', 'sonarcloud',
}
# Logins reserved by the agent's own GitHub account (no human can hold them). GraphQL types GitActor.user as User even for bot accounts, so the account type says nothing here.
RESERVED_AGENT_LOGIN = {'copilot': 'Copilot'}
NEUTRAL = {'github', 'web-flow'}      # web-UI committer/merge identity: says nothing about who wrote the change
AUTO_RE = re.compile(r'(dependabot|renovate|github-actions|actions-user|pre-commit-ci|allcontributors|greenkeeper|imgbot|weblate|crowdin|transifex|semantic-release|release-please|\[bot\]$)', re.I)
NOREPLY = re.compile(r'^(?:\d+\+)?([^@]+)@users\.noreply\.github\.com$', re.I)


def norm(x):
    return re.sub(r'\[bot\]$', '', (x or '').strip().lower())


class Resolver:
    def __init__(self, overrides=None):
        self.agents = dict(AGENT_LOGIN); self.auto = set(AUTO_LOGIN)
        if overrides:
            o = json.load(open(overrides, encoding='utf-8'))
            self.agents.update({norm(k): v for k, v in (o.get('agents') or {}).items()})
            self.auto |= {norm(x) for x in (o.get('automation') or [])}

    def login_agent(self, login, typ=None, raw=None):
        n = norm(login)
        if n not in self.agents: return None
        if n in NEEDS_BOT and not ((raw or login or '').lower().endswith('[bot]') or typ == 'Bot'): return None
        return self.agents[n]

    def email_agent(self, email):
        for rx, a in AGENT_EMAIL:
            if email and rx.match(email.strip()): return a
        return None

    def identity(self, p):
        """p = {name, email, user:{login, __typename}} (GraphQL Gitactivity actor). Returns (kind, label)."""
        p = p or {}
        u = p.get('user') or {}
        login, typ, email, name = u.get('login'), u.get('__typename'), p.get('email'), p.get('name')
        if norm(login) in NEUTRAL or (not login and (norm(name) in NEUTRAL or (email or '').lower() == 'noreply@github.com')): return 'unresolved', 'github-web'
        if login:
            a = self.login_agent(login, typ)
            if a: return 'agent', a
            if norm(login) in RESERVED_AGENT_LOGIN: return 'agent', RESERVED_AGENT_LOGIN[norm(login)]
            ea = self.email_agent(email)
            if ea and norm(login) in NEEDS_BOT and typ is None: return 'agent', ea      # only for the old cache, which has no account type
            n = norm(login)
            if n in self.auto or AUTO_RE.search(login) or typ == 'Bot': return 'automation', login
            return ('human_account' if typ == 'User' else 'account'), login
        ea = self.email_agent(email)
        if ea: return 'agent', ea
        m = NOREPLY.match(email or '')
        if m:
            n = norm(m.group(1).split('+')[-1])
            if n in self.auto or AUTO_RE.search(m.group(1)): return 'automation', n
            a = self.agents.get(n)
            if a and n not in NEEDS_BOT: return 'agent', a
            return 'account', n
        return 'unresolved', name or email or ''

    def opener(self, login, typ):
        a = self.login_agent(login, typ, raw=login)
        if a: return 'agent', a
        if norm(login) in RESERVED_AGENT_LOGIN: return 'agent', RESERVED_AGENT_LOGIN[norm(login)]    # same rule as for commit authors (GraphQL types bot accounts as User)
        if not login: return 'unresolved', ''
        n = norm(login)
        if n in self.auto or AUTO_RE.search(login) or typ == 'Bot': return 'automation', login
        return ('human_account' if typ == 'User' else 'account'), login
