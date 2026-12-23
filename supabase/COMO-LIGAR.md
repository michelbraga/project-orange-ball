# Como ligar o login (uma vez só, cerca de 20 a 30 minutos)

Sem estes passos o site funciona normalmente, e o login aparece como "em breve".

1. **Supabase:** crie a conta e um projeto em https://supabase.com (plano Free; região São Paulo, se houver). Ligue a verificação em duas etapas na sua conta.
2. **Tabela e regras:** no projeto, abra *SQL Editor*, cole `supabase/schema.sql` inteiro e clique em *Run*.
3. **Google:** em https://console.cloud.google.com crie um projeto e abra *Google Auth Platform*.
   - Preencha a tela de consentimento (tipo *External*) só com os dados básicos: nome, e-mail e perfil.
   - Crie um cliente OAuth do tipo *Web application*. Em *Authorized redirect URIs*, ponha `https://SEU-PROJETO.supabase.co/auth/v1/callback`.
   - Em *Branding*, preencha a página inicial (`https://michelbraga.github.io/project-orange-ball/`), a política de privacidade (`https://michelbraga.github.io/project-orange-ball/privacidade.html`) e os domínios autorizados (`michelbraga.github.io` e `SEU-PROJETO.supabase.co`).
   - Publique o app (*In production*), senão só entram as contas que você cadastrar como teste.
4. **Google no Supabase:** em *Authentication > Sign In / Providers*, ligue *Google* e cole o Client ID e o Client Secret. Desligue *Email*: assim o Supabase nunca envia e-mail.
5. **Endereços:** em *Authentication > URL Configuration*, ponha `https://michelbraga.github.io/project-orange-ball/` em *Site URL* e em *Redirect URLs*. Para testar no Mac, acrescente `http://localhost:8000/`.
6. **Site:** em *Project Settings > API Keys*, copie a chave **publishable** (`sb_publishable_...`) e a URL do projeto para `site/config.js`. A chave **secret** nunca entra no site nem no repositório.

## Antes de publicar: o teste de privacidade

Com duas contas Google diferentes, cada uma com uma liga: nenhuma pode ver, alterar ou apagar a liga da outra, e sem login a tabela não devolve nada.
No Supabase, *Advisors > Security* não pode apontar alerta na tabela `ligas`.
