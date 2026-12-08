import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'UniRideSite.settings')
django.setup()

from django.contrib.auth.models import User
from UniRideSite.models import Aluno, Veiculo, Trajeto, Solicitacao, Avaliacao

# Senha de todos os usuarios de teste (para logar no site)
SENHA_TESTE = 'uniride123'

Avaliacao.objects.all().delete()
Solicitacao.objects.all().delete()
Trajeto.objects.all().delete()
Veiculo.objects.all().delete()
Aluno.objects.all().delete()
# Apaga so os usuarios de teste (e-mail @teste.com) e as contas das personas do Demo Day;
# o superusuario do admin fica
EMAILS_PERSONAS = ['pedro@puc-rio.br', 'lara@puc-rio.br']
User.objects.filter(username__endswith='@teste.com').delete()
User.objects.filter(username__in=EMAILS_PERSONAS).delete()
print('Tabelas limpas.')


def criar_aluno(nome, email, matricula, curso):
    '''Cria o usuario de login (username = e-mail) e o aluno ligado a ele.'''
    user = User.objects.create_user(username=email, email=email, password=SENHA_TESTE)
    return Aluno.objects.create(user=user, nome=nome, email=email, matricula=matricula, curso=curso)

print('Alunos no banco:', Aluno.objects.count())
print('Veiculos no banco:', Veiculo.objects.count())
print('Trajetos no banco:', Trajeto.objects.count())
print('Solicitacoes no banco:', Solicitacao.objects.count())
print('Avaliacoes no banco:', Avaliacao.objects.count())


bernardo = criar_aluno(nome='Bernardo', email='bernardo@teste.com', matricula='2310001', curso='Engenharia de Producao')
ana = criar_aluno(nome='Ana', email='ana@teste.com', matricula='2310002', curso='Engenharia Civil')
lucas = criar_aluno(nome='Lucas', email='lucas@teste.com', matricula='2310003', curso='Administracao')
mariana = criar_aluno(nome='Mariana', email='mariana@teste.com', matricula='2310004', curso='Direito')
joao = criar_aluno(nome='Joao', email='joao@teste.com', matricula='2310005', curso='Engenharia de Producao')
sofia = criar_aluno(nome='Sofia', email='sofia@teste.com', matricula='2310006', curso='Psicologia')
# Personas do pitch, usadas na simulação do Demo Day
pedro = criar_aluno(nome='Pedro', email='pedro@puc-rio.br', matricula='2310007', curso='Engenharia')
lara = criar_aluno(nome='Lara', email='lara@puc-rio.br', matricula='2310008', curso='Ciências Sociais')
print('Alunos criados.')

#criar os veiculos (so quem oferece carona tem carro)
Veiculo.objects.create(motorista=ana, placa='ABC1D23', modelo='Chevrolet Onix', cor='Branco')
Veiculo.objects.create(motorista=lucas, placa='EFG4H56', modelo='Hyundai HB20', cor='Prata')
Veiculo.objects.create(motorista=mariana, placa='IJK7L89', modelo='Volkswagen Gol', cor='Preto')
Veiculo.objects.create(motorista=pedro, placa='MNO2P34', modelo='Honda Civic', cor='Cinza')
print('Veiculos criados.')

#criar os trajetos
#quem oferece carona
trajeto_ana = Trajeto.objects.create(aluno=ana, tipo=Trajeto.OFERECE, origem='Botafogo', horario='07:30', vagas=3, seg=True, qua=True, sex=True)
trajeto_lucas = Trajeto.objects.create(aluno=lucas, tipo=Trajeto.OFERECE, origem='Tijuca', horario='08:00', vagas=2, ter=True, qui=True)
trajeto_mariana = Trajeto.objects.create(aluno=mariana, tipo=Trajeto.OFERECE, origem='Copacabana', horario='07:00', vagas=4, seg=True, ter=True, qua=True, qui=True, sex=True)
# Pedro (persona): vai de carro para a PUC todos os dias, com 3 lugares vagos
trajeto_pedro = Trajeto.objects.create(aluno=pedro, tipo=Trajeto.OFERECE, origem='Tijuca', horario='07:00', vagas=3, seg=True, ter=True, qua=True, qui=True, sex=True)
#quem procura carona
trajeto_bernardo = Trajeto.objects.create(aluno=bernardo, tipo=Trajeto.PROCURA, origem='Botafogo', horario='07:30', seg=True, qua=True, sex=True)
trajeto_joao = Trajeto.objects.create(aluno=joao, tipo=Trajeto.PROCURA, origem='Tijuca', horario='08:00', ter=True, qui=True)
trajeto_sofia = Trajeto.objects.create(aluno=sofia, tipo=Trajeto.PROCURA, origem='Copacabana', horario='07:00', seg=True, ter=True, qua=True, qui=True, sex=True)
# Lara (persona): mora na Zona Norte e procura carona barata e direta todos os dias
trajeto_lara = Trajeto.objects.create(aluno=lara, tipo=Trajeto.PROCURA, origem='Tijuca', horario='07:00', seg=True, ter=True, qua=True, qui=True, sex=True)
print('Trajetos criados.')



#criar as solicitacoes (pedidos de carona)
# Pedidos aceitos
pedido_bernardo_ana = Solicitacao.objects.create(trajeto=trajeto_ana, passageiro=bernardo, status=Solicitacao.ACEITA)
pedido_joao_lucas = Solicitacao.objects.create(trajeto=trajeto_lucas, passageiro=joao, status=Solicitacao.ACEITA)
pedido_sofia_mariana = Solicitacao.objects.create(trajeto=trajeto_mariana, passageiro=sofia, status=Solicitacao.ACEITA)
# Pedro já levou o Joao antes, para ter histórico e nota na demonstração.
# A Lara fica SEM pedido: ela pede a carona do Pedro ao vivo no Demo Day.
pedido_joao_pedro = Solicitacao.objects.create(trajeto=trajeto_pedro, passageiro=joao, status=Solicitacao.ACEITA)
#pedidos ainda sem resposta (o status PENDENTE)
Solicitacao.objects.create(trajeto=trajeto_mariana, passageiro=bernardo)
Solicitacao.objects.create(trajeto=trajeto_lucas, passageiro=sofia)
#pedido recusado
Solicitacao.objects.create(trajeto=trajeto_ana, passageiro=joao, status=Solicitacao.RECUSADA)
print('Solicitacoes criadas.')




#criar as avaliacoes (so de caronas aceitas) ----------
#carona de Bernardo com Ana
Avaliacao.objects.create(solicitacao=pedido_bernardo_ana, avaliador=bernardo, avaliado=ana, estrelas=5, comentario='Carona tranquila e pontual.')
Avaliacao.objects.create(solicitacao=pedido_bernardo_ana, avaliador=ana, avaliado=bernardo, estrelas=5, comentario='Passageiro educado e chegou na hora.')
#carona de Joao com Lucas
Avaliacao.objects.create(solicitacao=pedido_joao_lucas, avaliador=joao, avaliado=lucas, estrelas=4, comentario='Boa conversa, mas saiu um pouco atrasado.')
Avaliacao.objects.create(solicitacao=pedido_joao_lucas, avaliador=lucas, avaliado=joao, estrelas=5, comentario='Sem nenhum problema.')
#carona de Sofia com Mariana (sem comentario)
Avaliacao.objects.create(solicitacao=pedido_sofia_mariana, avaliador=sofia, avaliado=mariana, estrelas=5, comentario='Direção segura e carro limpo.')
Avaliacao.objects.create(solicitacao=pedido_sofia_mariana, avaliador=mariana, avaliado=sofia, estrelas=4)
#carona de Joao com Pedro
Avaliacao.objects.create(solicitacao=pedido_joao_pedro, avaliador=joao, avaliado=pedro, estrelas=5, comentario='Muito pontual e dividiu os custos de forma justa.')
Avaliacao.objects.create(solicitacao=pedido_joao_pedro, avaliador=pedro, avaliado=joao, estrelas=5, comentario='Ótima companhia no caminho.')
print('Avaliacoes criadas.')