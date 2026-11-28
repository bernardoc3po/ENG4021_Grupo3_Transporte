from urllib.parse import urlparse

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from UniRideSite.models import Aluno, Solicitacao, Trajeto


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