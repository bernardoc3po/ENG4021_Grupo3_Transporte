from urllib.parse import urlparse
from datetime import time

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from UniRideSite.views import calcular_compatibilidade
from UniRideSite.models import Aluno, Avaliacao, Solicitacao, Trajeto


def criar_aluno(nome, email, matricula):
    user = User.objects.create_user(username=email, email=email, password='uniride123')
    return Aluno.objects.create(user=user, nome=nome, email=email, matricula=matricula, curso='Teste')


class ResponderSolicitacaoTests(TestCase):
    '''B5: o motorista aceita ou recusa pedidos da própria carona.'''

    def setUp(self):
        self.motorista = criar_aluno('Mariana', 'mariana@teste.com', '1')
        self.passageiro = criar_aluno('Bernardo', 'bernardo@teste.com', '2')
        self.outro = criar_aluno('Joao', 'joao@teste.com', '3')
        self.trajeto = Trajeto.objects.create(aluno=self.motorista, tipo=Trajeto.OFERECE,
                                              origem='Copacabana', horario='07:00', vagas=1, seg=True)
        self.pedido = Solicitacao.objects.create(trajeto=self.trajeto, passageiro=self.passageiro)
        self.url = reverse('responder-solicitacao', args=[self.pedido.id])

    def responder(self, email, acao):
        self.client.login(username=email, password='uniride123')
        return self.client.post(self.url, {'acao': acao})

    def status(self):
        self.pedido.refresh_from_db()
        return self.pedido.status

    def test_motorista_aceita(self):
        r = self.responder('mariana@teste.com', 'aceitar')
        self.assertRedirects(r, reverse('minhas-caronas'))
        self.assertEqual(self.status(), Solicitacao.ACEITA)

    def test_motorista_recusa(self):
        self.responder('mariana@teste.com', 'recusar')
        self.assertEqual(self.status(), Solicitacao.RECUSADA)

    def test_quem_nao_e_dono_nao_responde(self):
        self.responder('joao@teste.com', 'aceitar')
        self.assertEqual(self.status(), Solicitacao.PENDENTE)

    def test_nao_aceita_sem_vaga(self):
        Solicitacao.objects.create(trajeto=self.trajeto, passageiro=self.outro, status=Solicitacao.ACEITA)
        self.responder('mariana@teste.com', 'aceitar')
        self.assertEqual(self.status(), Solicitacao.PENDENTE)

    def test_pedido_ja_respondido_nao_muda(self):
        self.pedido.status = Solicitacao.RECUSADA
        self.pedido.save()
        self.responder('mariana@teste.com', 'aceitar')
        self.assertEqual(self.status(), Solicitacao.RECUSADA)

    def test_get_nao_e_permitido(self):
        self.client.login(username='mariana@teste.com', password='uniride123')
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 405)
        self.assertEqual(self.status(), Solicitacao.PENDENTE)

    def test_deslogado_vai_para_login(self):
        r = self.client.post(self.url, {'acao': 'aceitar'})
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('login'), r['Location'])
        self.assertEqual(self.status(), Solicitacao.PENDENTE)


class CriarContaTests(TestCase):
    '''Bloco A - parte 3: cadastro de aluno com e-mail institucional.'''

    def dados(self, **mudancas):
        d = {'nome': 'Maria Silva', 'email': 'maria@puc-rio.br', 'matricula': '2410001',
             'curso': 'Direito', 'senha': 'senhaforte', 'senha2': 'senhaforte', 'termos': 'on'}
        d.update(mudancas)
        return d

    def test_cria_usuario_e_aluno_e_entra(self):
        r = self.client.post(reverse('criar-conta'), self.dados())
        self.assertRedirects(r, reverse('home'))
        aluno = Aluno.objects.get(email='maria@puc-rio.br')
        self.assertEqual(aluno.user.username, 'maria@puc-rio.br')
        self.assertTrue(self.client.login(username='maria@puc-rio.br', password='senhaforte'))

    def test_recusa_email_fora_da_puc(self):
        self.client.post(reverse('criar-conta'), self.dados(email='maria@gmail.com'))
        self.assertFalse(Aluno.objects.exists())
        self.assertFalse(User.objects.exists())

    def test_recusa_senhas_diferentes(self):
        self.client.post(reverse('criar-conta'), self.dados(senha2='outrasenha'))
        self.assertFalse(Aluno.objects.exists())

    def test_recusa_email_ou_matricula_repetidos(self):
        criar_aluno('Joao', 'joao@puc-rio.br', '2410009')
        self.client.post(reverse('criar-conta'), self.dados(email='joao@puc-rio.br'))
        self.client.post(reverse('criar-conta'), self.dados(matricula='2410009'))
        self.assertEqual(Aluno.objects.count(), 1)

    def test_recusa_sem_aceitar_termos(self):
        dados = self.dados()
        del dados['termos']
        self.client.post(reverse('criar-conta'), dados)
        self.assertFalse(Aluno.objects.exists())

class LoginTests(TestCase):
    '''Bloco 4: erros no login não quebram a página.'''

    def setUp(self):
        criar_aluno('Ana', 'ana@puc-rio.br', '1234567')

    def test_senha_errada_mostra_erro(self):
        r = self.client.post(reverse('login'), {'email': 'ana@puc-rio.br', 'senha': 'errada'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'E-mail ou senha incorretos.')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_email_com_maiuscula_e_espaco_entra(self):
        r = self.client.post(reverse('login'), {'email': '  ANA@PUC-RIO.BR ', 'senha': 'uniride123'})
        self.assertRedirects(r, reverse('home'), fetch_redirect_response=False)

    def test_envio_sem_campos_nao_quebra(self):
        r = self.client.post(reverse('login'), {})
        self.assertEqual(r.status_code, 200)


class RecuperarSenhaTests(TestCase):
    '''Bloco 4: recuperar senha por e-mail.'''

    def setUp(self):
        criar_aluno('Ana', 'ana@puc-rio.br', '1234567')

    def test_email_cadastrado_recebe_link(self):
        self.client.post(reverse('recuperar-senha'), {'email': 'ana@puc-rio.br'})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['ana@puc-rio.br'])
        self.assertIn('/nova-senha/', mail.outbox[0].body)

    def test_email_desconhecido_nao_envia_e_nao_quebra(self):
        r = self.client.post(reverse('recuperar-senha'), {'email': 'x@puc-rio.br'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_link_do_email_permite_trocar_a_senha(self):
        self.client.post(reverse('recuperar-senha'), {'email': 'ana@puc-rio.br'})
        link = next(p for p in mail.outbox[0].body.split() if p.startswith('http'))
        r = self.client.get(urlparse(link).path, follow=True)
        self.assertEqual(r.status_code, 200)
        url_do_formulario = r.redirect_chain[-1][0]
        self.client.post(url_do_formulario, {'new_password1': 'outra-senha-123',
                                             'new_password2': 'outra-senha-123'})
        self.assertTrue(self.client.login(username='ana@puc-rio.br', password='outra-senha-123'))

    def test_formulario_envia_por_post(self):
        '''A tela precisa enviar por POST, senão a view nunca recebe o e-mail.'''
        r = self.client.get(reverse('recuperar-senha'))
        self.assertContains(r, 'method="post"')

    def test_link_entrar_aponta_para_o_login(self):
        '''O link "Entrar" usa a rota do login, e não o nome do arquivo de protótipo.'''
        r = self.client.get(reverse('recuperar-senha'))
        self.assertContains(r, 'href="%s">Entrar</a>' % reverse('login'))
        self.assertNotContains(r, 'login.html')

class AvaliarUsuarioTests(TestCase):
    '''Bloco 1: depois de uma carona aceita, passageiro e motorista se avaliam.'''

    def setUp(self):
        self.motorista = criar_aluno('Ana', 'ana@teste.com', '1')
        self.passageiro = criar_aluno('Joao', 'joao@teste.com', '2')
        self.outro = criar_aluno('Bernardo', 'bernardo@teste.com', '3')
        trajeto = Trajeto.objects.create(aluno=self.motorista, tipo=Trajeto.OFERECE,
                                         origem='Botafogo', horario='07:20', vagas=2, seg=True)
        self.carona = Solicitacao.objects.create(trajeto=trajeto, passageiro=self.passageiro,
                                                 status=Solicitacao.ACEITA)
        self.url = reverse('avaliar-usuario', args=[self.carona.id])

    def avaliar(self, email, estrelas='4'):
        self.client.login(username=email, password='uniride123')
        return self.client.post(self.url, {'estrelas': estrelas, 'comentario': 'Tudo certo'})

    def test_motorista_avalia_passageiro_e_nota_do_perfil_muda(self):
        r = self.avaliar('ana@teste.com', '4')
        self.assertRedirects(r, self.url)
        avaliacao = Avaliacao.objects.get()
        self.assertEqual(avaliacao.avaliado, self.passageiro)
        self.assertEqual(avaliacao.estrelas, 4)
        # A nota do Perfil é a média das avaliações recebidas
        self.client.login(username='joao@teste.com', password='uniride123')
        self.assertEqual(self.client.get(reverse('perfil')).context['nota'], 4)

    def test_passageiro_avalia_motorista(self):
        self.client.login(username='joao@teste.com', password='uniride123')
        self.client.post(self.url, {'estrelas': '5', 'comentario': 'Tudo certo', 'destaques': 'Pontualidade'})
        avaliacao = Avaliacao.objects.get()
        self.assertEqual(avaliacao.avaliado, self.motorista)
        self.assertEqual(avaliacao.comentario, 'Destaques: Pontualidade. Tudo certo')

    def test_quem_nao_participou_recebe_404(self):
        r = self.avaliar('bernardo@teste.com')
        self.assertEqual(r.status_code, 404)
        self.assertFalse(Avaliacao.objects.exists())

    def test_carona_nao_aceita_nao_pode_ser_avaliada(self):
        self.carona.status = Solicitacao.PENDENTE
        self.carona.save()
        r = self.avaliar('ana@teste.com')
        self.assertRedirects(r, reverse('minhas-caronas'))
        self.assertFalse(Avaliacao.objects.exists())

    def test_avaliar_duas_vezes_mantem_a_primeira(self):
        self.avaliar('ana@teste.com', '4')
        self.avaliar('ana@teste.com', '1')
        self.assertEqual(Avaliacao.objects.count(), 1)
        self.assertEqual(Avaliacao.objects.get().estrelas, 4)

    def test_nota_fora_de_1_a_5_nao_e_salva(self):
        r = self.avaliar('ana@teste.com', '7')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Avaliacao.objects.exists())

    def test_deslogado_vai_para_login(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('login'), r['Location'])

class CompatibilidadeTests(TestCase):
    '''Bloco 2 (C2): regra da compatibilidade entre o trajeto do aluno e uma carona.'''

    def trajeto(self, **mudancas):
        # Trajeto de base: Botafogo → PUC-Rio, 07:30, seg/qua/sex.
        # Não precisa salvar no banco: a função só lê os campos.
        dados = {'origem': 'Botafogo', 'destino': 'PUC-Rio', 'horario': time(7, 30),
                 'seg': True, 'qua': True, 'sex': True}
        dados.update(mudancas)
        return Trajeto(**dados)

    def test_trajeto_igual_da_100(self):
        self.assertEqual(calcular_compatibilidade(self.trajeto(), self.trajeto()), 100)

    def test_destino_diferente_da_menos_de_100(self):
        nota = calcular_compatibilidade(self.trajeto(), self.trajeto(destino='UFRJ'))
        self.assertEqual(nota, 60)

    def test_origem_diferente_perde_40(self):
        self.assertEqual(calcular_compatibilidade(self.trajeto(), self.trajeto(origem='Tijuca')), 60)

    def test_horario_ate_30_minutos_conta(self):
        self.assertEqual(calcular_compatibilidade(self.trajeto(), self.trajeto(horario=time(8, 0))), 100)

    def test_horario_acima_de_30_minutos_nao_conta(self):
        self.assertEqual(calcular_compatibilidade(self.trajeto(), self.trajeto(horario=time(8, 1))), 90)

    def test_sem_dia_em_comum_nao_conta(self):
        outro = self.trajeto(seg=False, qua=False, sex=False, ter=True, qui=True)
        self.assertEqual(calcular_compatibilidade(self.trajeto(), outro), 90)

    def test_ignora_maiusculas_e_espacos(self):
        outro = self.trajeto(origem='  botafogo ', destino='puc-rio')
        self.assertEqual(calcular_compatibilidade(self.trajeto(), outro), 100)


class CompatibilidadeTelasTests(TestCase):
    '''Bloco 2 (C6): a busca e os detalhes mostram a compatibilidade do aluno logado.'''

    def setUp(self):
        ana = criar_aluno('Ana', 'ana@puc-rio.br', '1')
        lucas = criar_aluno('Lucas', 'lucas@puc-rio.br', '2')
        self.joao = criar_aluno('Joao', 'joao@puc-rio.br', '3')
        criar_aluno('Novo', 'novo@puc-rio.br', '4')  # aluno sem trajeto
        self.carona_ana = Trajeto.objects.create(aluno=ana, tipo=Trajeto.OFERECE, origem='Botafogo',
                                                 horario=time(7, 30), vagas=3, seg=True, qua=True, sex=True)
        self.carona_lucas = Trajeto.objects.create(aluno=lucas, tipo=Trajeto.OFERECE, origem='Tijuca',
                                                   horario=time(8, 0), vagas=2, ter=True, qui=True)
        # João procura carona saindo da Tijuca às 08:00, terça e quinta
        Trajeto.objects.create(aluno=self.joao, tipo=Trajeto.PROCURA, origem='Tijuca',
                               horario=time(8, 0), ter=True, qui=True)

    def entrar(self, email):
        self.client.login(username=email, password='uniride123')

    def compatibilidades_da_busca(self):
        caronas = self.client.get(reverse('caronas-encontradas')).context['caronas']
        return {carona.aluno.nome: carona.compatibilidade for carona in caronas}

    def compatibilidade_dos_detalhes(self, carona):
        return self.client.get(reverse('detalhes-carona', args=[carona.id])).context['carona'].compatibilidade

    def test_busca_calcula_um_valor_para_cada_carona(self):
        self.entrar('joao@puc-rio.br')
        self.assertEqual(self.compatibilidades_da_busca(), {'Ana': 50, 'Lucas': 100})

    def test_busca_nao_mostra_mais_o_94_fixo(self):
        self.entrar('joao@puc-rio.br')
        resposta = self.client.get(reverse('caronas-encontradas'))
        self.assertContains(resposta, '100%')
        self.assertContains(resposta, '50%')
        self.assertNotContains(resposta, '94%')

    def test_detalhes_mostram_o_mesmo_valor_da_busca(self):
        self.entrar('joao@puc-rio.br')
        busca = self.compatibilidades_da_busca()
        self.assertEqual(self.compatibilidade_dos_detalhes(self.carona_ana), busca['Ana'])
        self.assertEqual(self.compatibilidade_dos_detalhes(self.carona_lucas), busca['Lucas'])
        self.assertNotContains(self.client.get(reverse('detalhes-carona', args=[self.carona_ana.id])), '94%')

    def test_sem_trajeto_nao_mostra_numero(self):
        self.entrar('novo@puc-rio.br')
        self.assertEqual(self.compatibilidades_da_busca(), {'Ana': None, 'Lucas': None})
        self.assertIsNone(self.compatibilidade_dos_detalhes(self.carona_ana))

    def test_usa_o_trajeto_mais_recente_do_aluno(self):
        # João cadastra um trajeto novo igual ao da Ana: a compatibilidade com ela vai a 100
        Trajeto.objects.create(aluno=self.joao, tipo=Trajeto.PROCURA, origem='Botafogo',
                               horario=time(7, 30), seg=True, qua=True, sex=True)
        self.entrar('joao@puc-rio.br')
        self.assertEqual(self.compatibilidades_da_busca()['Ana'], 100)

class MeuTrajetoTests(TestCase):
    '''Tela "Meu trajeto": valida os campos e edita o trajeto em vez de duplicar.'''

    def setUp(self):
        self.aluno = criar_aluno('Lara', 'lara@puc-rio.br', '1')
        self.client.login(username='lara@puc-rio.br', password='uniride123')
        self.url = reverse('cadastrar-trajeto')
        self.dados = {'tipo': 'OFERECE', 'origem': 'Tijuca', 'destino': 'PUC-Rio',
                      'horario': '07:00', 'dias': ['seg', 'qua'], 'vagas': '3'}

    def salvar(self, **mudancas):
        dados = dict(self.dados, **mudancas)
        return self.client.post(self.url, {k: v for k, v in dados.items() if v is not None})

    def test_salva_e_volta_para_o_inicio(self):
        resposta = self.salvar()
        self.assertRedirects(resposta, reverse('home'))
        trajeto = self.aluno.trajetos.get()
        self.assertEqual((trajeto.origem, trajeto.vagas, trajeto.seg, trajeto.ter), ('Tijuca', 3, True, False))

    def test_salvar_de_novo_edita_em_vez_de_duplicar(self):
        self.salvar()
        self.salvar(origem='Botafogo', tipo='PROCURA', vagas=None)
        self.assertEqual(self.aluno.trajetos.count(), 1)
        trajeto = self.aluno.trajetos.get()
        self.assertEqual((trajeto.origem, trajeto.tipo, trajeto.vagas), ('Botafogo', 'PROCURA', 0))

    def test_campos_faltando_nao_quebram_e_nao_salvam(self):
        for falta in ['tipo', 'origem', 'horario', 'dias', 'vagas']:
            resposta = self.salvar(**{falta: None})
            self.assertEqual(resposta.status_code, 200, falta)
        self.assertEqual(self.aluno.trajetos.count(), 0)

    def test_tela_abre_preenchida_com_o_trajeto_atual(self):
        self.salvar()
        html = self.client.get(self.url).content.decode()
        self.assertIn('value="Tijuca"', html)
        self.assertIn('value="07:00"', html)

    def test_aluno_novo_abre_a_tela_sem_bairro(self):
        self.assertNotIn('value="Botafogo"', self.client.get(self.url).content.decode())



class CsrfVencidoTests(TestCase):
    '''Formulário com código de segurança vencido não mostra a página 403.'''

    def test_volta_para_a_pagina_de_origem(self):
        aluno = criar_aluno('Lara', 'lara@puc-rio.br', '1')
        motorista = criar_aluno('Pedro', 'pedro@puc-rio.br', '2')
        carona = Trajeto.objects.create(aluno=motorista, tipo=Trajeto.OFERECE, origem='Tijuca',
                                        horario=time(7, 0), vagas=3, seg=True)
        cliente = self.client_class(enforce_csrf_checks=True)
        cliente.login(username='lara@puc-rio.br', password='uniride123')
        detalhes = reverse('detalhes-carona', args=[carona.id])
        resposta = cliente.post(reverse('solicitar-carona', args=[carona.id]),
                                HTTP_REFERER='http://testserver' + detalhes + '#confirmar')
        self.assertRedirects(resposta, detalhes, fetch_redirect_response=False)
        self.assertFalse(Solicitacao.objects.exists())

    def test_sem_pagina_de_origem_vai_para_o_login(self):
        cliente = self.client_class(enforce_csrf_checks=True)
        resposta = cliente.post(reverse('login'), {'email': 'x', 'senha': 'y'})
        self.assertRedirects(resposta, reverse('login'), fetch_redirect_response=False)

    def test_codespaces_volta_para_a_pagina_e_nao_para_o_login(self):
        # No Codespaces o Django recebe Host=localhost:8000, mas a página veio de …app.github.dev
        criar_aluno('Pedro', 'pedro@puc-rio.br', '3')
        cliente = self.client_class(enforce_csrf_checks=True)
        cliente.login(username='pedro@puc-rio.br', password='uniride123')
        resposta = cliente.post(reverse('cadastrar-trajeto'), HTTP_HOST='localhost:8000',
                                HTTP_REFERER='https://abc-8000.app.github.dev/trajeto/')
        self.assertRedirects(resposta, reverse('cadastrar-trajeto'), fetch_redirect_response=False)

