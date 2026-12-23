/* Conexão com o banco (Supabase). Os dois valores são públicos por natureza: quem protege os dados são as regras
 * de acesso do banco (supabase/schema.sql). NUNCA coloque aqui a chave secreta (sb_secret_... ou service_role).
 * Vazio = login ainda não disponível no site publicado; em localhost, o site entra em modo de teste. */
window.OB_CONFIG = {
  supabaseUrl: 'https://wgeuxvvibjkwffntnsdd.supabase.co',
  supabaseKey: 'sb_publishable_ROgmokIUiLz3FKHKccZkLA_I8gA6Gyc',
};
