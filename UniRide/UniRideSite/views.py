from urllib.parse import urlparse

from django.contrib.auth import authenticate, login as entrar, logout as deslogar
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Avg
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from UniRideSite.models import Aluno, Avaliacao, Solicitacao, Trajeto
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def aluno_logado(request):
    '''Devolve o Aluno de quem está logado.'''
    return get_object_or_404(Aluno, user=request.user)

DIAS_DA_SEMANA = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sab']

def calcular_compatibilidade(trajeto_aluno, trajeto_carona):
    '''Devolve de 0 a 100 o quanto uma carona combina com o trajeto do aluno.
    Mesma origem: 40 | mesmo destino: 40 | horário até 30 min de diferença: 10 |
    pelo menos um dia em comum: 10.'''
    pontos = 0

    # Origem e destino: ignora maiúsculas e espaços ("botafogo " = "Botafogo")
    if trajeto_aluno.origem.strip().lower() == trajeto_carona.origem.strip().lower():
        pontos += 40
    if trajeto_aluno.destino.strip().lower() == trajeto_carona.destino.strip().lower():
        pontos += 40

    # Horário: compara em minutos desde a meia-noite
    minutos_aluno = trajeto_aluno.horario.hour * 60 + trajeto_aluno.horario.minute
    minutos_carona = trajeto_carona.horario.hour * 60 + trajeto_carona.horario.minute
    if abs(minutos_aluno - minutos_carona) <= 30:
        pontos += 10

    # Dias: basta um dia em que os dois vão
    if any(getattr(trajeto_aluno, dia) and getattr(trajeto_carona, dia) for dia in DIAS_DA_SEMANA):
        pontos += 10

    return pontos

def login(request):
    '''Tela 1 - Login: confere e-mail e senha e abre a sessão do aluno.'''
    erro = None
    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        senha = request.POST.get('senha', '')
        user = authenticate(request, username=email, password=senha)
        if user is not None:
            entrar(request, user)
            return redirect('home')
        erro = 'E-mail ou senha incorretos.'
    return render(request, 'login.html', {'erro': erro})


def criar_conta(request):
    '''Tela 1.1 - Criar conta: cria o usuário de login e o aluno ligado a ele.'''
    erros = []
    if request.method == 'POST':
        nome = request.POST['nome'].strip()
        email = request.POST['email'].strip().lower()
        matricula = request.POST['matricula'].strip()
        curso = request.POST['curso'].strip()
        senha = request.POST['senha']
        senha2 = request.POST['senha2']

        if not email.endswith('@puc-rio.br'):
            erros.append('Use seu e-mail institucional (@puc-rio.br).')
        if User.objects.filter(username=email).exists() or Aluno.objects.filter(email=email).exists():
            erros.append('Já existe uma conta com este e-mail.')
        if Aluno.objects.filter(matricula=matricula).exists():
            erros.append('Já existe uma conta com esta matrícula.')
        if len(senha) < 8:
            erros.append('A senha precisa ter pelo menos 8 caracteres.')
        if senha != senha2:
            erros.append('As senhas não são iguais.')
        if 'termos' not in request.POST:
            erros.append('É preciso aceitar os Termos de uso.')

        if not erros:
            # transaction.atomic: se der erro ao criar o aluno, o usuário também não é salvo
            with transaction.atomic():
                user = User.objects.create_user(username=email, email=email, password=senha)
                Aluno.objects.create(user=user, nome=nome, email=email, matricula=matricula, curso=curso)
            entrar(request, user)
            return redirect('home')
    return render(request, 'criar-conta.html', {'erros': erros})


def sair(request):
    '''Encerra a sessão e volta para o login.'''
    deslogar(request)
    return redirect('login')


@login_required
def home(request):
    '''Tela 2 - Início: mostra o trajeto do aluno.'''
    aluno = aluno_logado(request)
    trajeto = aluno.trajetos.filter(ativo=True).order_by('-id').first()
    nota = Avaliacao.objects.filter(avaliado=aluno).aggregate(media=Avg('estrelas'))['media']
    como_motorista = Solicitacao.objects.filter(trajeto__aluno=aluno, status=Solicitacao.ACEITA).count()
    como_passageiro = Solicitacao.objects.filter(passageiro=aluno, status=Solicitacao.ACEITA).count()
    return render(request, 'home.html', {
        'aluno': aluno,
        'trajeto': trajeto,
        'nota': nota,
        'total_caronas': como_motorista + como_passageiro,
    })


@login_required
def cadastrar_trajeto(request):
    '''Tela 3 - Meu trajeto: cria o trajeto do aluno ou edita o que ele já tem.'''
    aluno = aluno_logado(request)
    # Cada aluno tem um trajeto: salvar de novo EDITA o atual em vez de criar outro
    trajeto = aluno.trajetos.filter(ativo=True).order_by('-id').first()

    if request.method == 'POST':
        tipo = request.POST.get('tipo', '')
        origem = request.POST.get('origem', '').strip()
        destino = request.POST.get('destino', '').strip() or 'PUC-Rio'
        horario = request.POST.get('horario', '').strip()
        dias = request.POST.getlist('dias')
        vagas = request.POST.get('vagas', '')

        erros = []
        if tipo not in (Trajeto.OFERECE, Trajeto.PROCURA):
            erros.append('Escolha se você quer procurar ou oferecer carona.')
        if not origem:
            erros.append('Informe o bairro de onde você sai.')
        if not horario:
            erros.append('Informe o horário de saída.')
        if not dias:
            erros.append('Escolha pelo menos um dia da semana.')
        if tipo == Trajeto.OFERECE and vagas not in ('1', '2', '3', '4'):
            erros.append('Escolha quantas vagas você oferece.')

        if erros:
            for erro in erros:
                messages.error(request, erro)
            # Volta para a tela com o que a pessoa já tinha preenchido
            return render(request, 'cadastrar-trajeto.html', {
                'tipo': tipo, 'origem': origem, 'destino': destino,
                'horario': horario, 'dias': dias, 'vagas': vagas,
            })

        if trajeto is None:
            trajeto = Trajeto(aluno=aluno)
        trajeto.tipo = tipo
        trajeto.origem = origem
        trajeto.destino = destino
        trajeto.horario = horario
        trajeto.vagas = int(vagas) if tipo == Trajeto.OFERECE else 0
        for dia in DIAS_DA_SEMANA:
            setattr(trajeto, dia, dia in dias)
        trajeto.ativo = True
        trajeto.save()
        # Desativa trajetos antigos duplicados (criados antes desta correção)
        aluno.trajetos.exclude(id=trajeto.id).update(ativo=False)

        messages.success(request, 'Trajeto salvo!')
        return redirect('home')

    # Abre a tela preenchida com o trajeto atual, ou vazia para quem ainda não tem
    contexto = {'destino': 'PUC-Rio', 'dias': [], 'vagas': ''}
    if trajeto:
        contexto = {
            'tipo': trajeto.tipo, 'origem': trajeto.origem, 'destino': trajeto.destino,
            'horario': trajeto.horario.strftime('%H:%M'),
            'dias': [dia for dia in DIAS_DA_SEMANA if getattr(trajeto, dia)],
            'vagas': str(trajeto.vagas) if trajeto.vagas else '',
        }
    return render(request, 'cadastrar-trajeto.html', contexto)


@login_required
def caronas_encontradas(request):
    '''Tela 4 - Busca de caronas.'''
    caronas = Trajeto.objects.filter(tipo=Trajeto.OFERECE, ativo=True).annotate(nota=Avg('aluno__avaliacoes_recebidas__estrelas'))
    origem = request.GET.get('origem')
    horario = request.GET.get('horario')
    dia = request.GET.get('dia')
    if origem:
        caronas = caronas.filter(origem__icontains=origem)
    if horario:
        caronas = caronas.filter(horario=horario)
    if dia in ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sab']:
        caronas = caronas.filter(**{dia: True})

    # Compatibilidade de cada carona com o trajeto ativo mais recente do aluno logado.
    # Sem trajeto, fica None e a tela mostra "—".
    aluno = aluno_logado(request)
    trajeto_aluno = aluno.trajetos.filter(ativo=True).order_by('-id').first()
    caronas = list(caronas)
    for carona in caronas:
        if trajeto_aluno:
            carona.compatibilidade = calcular_compatibilidade(trajeto_aluno, carona)
        else:
            carona.compatibilidade = None
    
    return render(request, 'caronas-encontradas.html', {'caronas': caronas,'origem': origem,'horario': horario,'dia': dia})

@login_required
def detalhes_carona(request, id):
    '''Tela 5 - Detalhes de uma carona.'''
    carona = get_object_or_404(Trajeto, id=id)
    nota = Avaliacao.objects.filter(avaliado=carona.aluno).aggregate(media=Avg('estrelas'))['media']
    total_caronas = Solicitacao.objects.filter(trajeto__aluno=carona.aluno, status=Solicitacao.ACEITA).count()

    # Mesma regra e mesmo trajeto usados na busca, para os dois valores baterem
    aluno = aluno_logado(request)
    trajeto_aluno = aluno.trajetos.filter(ativo=True).order_by('-id').first()
    if trajeto_aluno:
        carona.compatibilidade = calcular_compatibilidade(trajeto_aluno, carona)
    else:
        carona.compatibilidade = None

    return render(request, 'detalhes-carona.html', {'carona': carona, 'nota': nota, 'total_caronas': total_caronas})


@login_required
def minhas_caronas(request):
    '''Tela 6 - Caronas do aluno (ativas e solicitações).'''
    aluno = aluno_logado(request)

    # Pedidos que o aluno fez como passageiro (já traz o motorista junto)
    pedidos = aluno.solicitacoes.select_related('trajeto__aluno')

    contexto = {
        'aluno': aluno,
        'caronas_aceitas': pedidos.filter(status=Solicitacao.ACEITA),
        'pedidos_pendentes': pedidos.filter(status=Solicitacao.PENDENTE),
        'pedidos_recusados': pedidos.filter(status=Solicitacao.RECUSADA),
    }

        # Se o aluno oferece carona, busca os pedidos recebidos no trajeto dele
    trajeto_motorista = aluno.trajetos.filter(tipo=Trajeto.OFERECE, ativo=True).order_by('-id').first()
    if trajeto_motorista:
        recebidos = trajeto_motorista.solicitacoes.select_related('passageiro')
        contexto['trajeto_motorista'] = trajeto_motorista
        contexto['pedidos_recebidos'] = recebidos.filter(status=Solicitacao.PENDENTE)
        contexto['passageiros_confirmados'] = recebidos.filter(status=Solicitacao.ACEITA)
   
    return render(request, 'minhas-caronas.html', contexto)


@login_required
def perfil(request):
    '''Tela 7 - Perfil do aluno.'''
    aluno = aluno_logado(request)
    trajeto = aluno.trajetos.filter(ativo=True).order_by('-id').first()
    nota = Avaliacao.objects.filter(avaliado=aluno).aggregate(media=Avg('estrelas'))['media']
    como_motorista = Solicitacao.objects.filter(trajeto__aluno=aluno, status=Solicitacao.ACEITA).count()
    como_passageiro = Solicitacao.objects.filter(passageiro=aluno, status=Solicitacao.ACEITA).count()
    return render(request, 'perfil.html', {
        'aluno': aluno,
        'trajeto': trajeto,
        'nota': nota,
        'total_caronas': como_motorista + como_passageiro,
    })

@login_required
def editar_perfil(request):
    '''Tela 7.1 - Editar perfil: salva nome e curso do aluno.'''
    aluno = aluno_logado(request)
    if request.method == 'POST':
        aluno.nome = request.POST['nome']
        aluno.curso = request.POST['curso']
        aluno.save()
        return redirect('perfil')
    trajeto = aluno.trajetos.filter(ativo=True).order_by('-id').first()
    return render(request, 'editar-perfil.html', {'aluno': aluno, 'trajeto': trajeto})

@login_required
def solicitar_carona(request, id):
    '''Cria um pedido de carona (PENDENTE) para o trajeto escolhido.'''
    carona = get_object_or_404(Trajeto, id=id)
    if request.method == 'POST':
        passageiro = aluno_logado(request)
        Solicitacao.objects.get_or_create(trajeto=carona, passageiro=passageiro)
    return redirect(reverse('detalhes-carona', args=[id]) + '#enviado')

def termos(request):
    '''Termos de Uso. Página pública: não colocar @login_required (o cadastro aponta para ela).'''
    return render(request, 'termos.html')

def recuperar_senha(request):
    '''Recuperar senha. Página pública: não colocar @login_required.'''
    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            link = request.build_absolute_uri(reverse('nova-senha', args=[uid, token]))
            send_mail(
                'UniRide - recuperação de senha',
                'Olá! Para criar uma nova senha, abra o link abaixo:\n\n' + link
                + '\n\nSe você não pediu isso, ignore este e-mail.',
                None,
                [user.email],
            )
        # A resposta é a mesma com e-mail cadastrado ou não,
        # para não revelar quem tem conta no UniRide.
    return render(request, 'recuperar-senha.html')

@login_required
@require_POST
def responder_solicitacao(request, id):
    '''O motorista aceita ou recusa um pedido de carona (B5).'''
    solicitacao = get_object_or_404(Solicitacao, id=id)
    trajeto = solicitacao.trajeto
    aluno = aluno_logado(request)
    acao = request.POST.get('acao')

    # Só o dono do trajeto pode responder
    if trajeto.aluno != aluno:
        messages.error(request, 'Você só pode responder pedidos da sua própria carona.')
        return redirect('minhas-caronas')

    # Só pedidos que ainda estão esperando resposta
    if solicitacao.status != Solicitacao.PENDENTE:
        messages.error(request, 'Este pedido já foi respondido.')
        return redirect('minhas-caronas')

    if acao == 'aceitar':
        aceitas = trajeto.solicitacoes.filter(status=Solicitacao.ACEITA).count()
        if aceitas >= trajeto.vagas:
            messages.error(request, 'Sua carona não tem mais vagas.')
            return redirect('minhas-caronas')
        solicitacao.status = Solicitacao.ACEITA
        solicitacao.save()
        messages.success(request, f'{solicitacao.passageiro.nome} entrou na sua carona!')
    elif acao == 'recusar':
        solicitacao.status = Solicitacao.RECUSADA
        solicitacao.save()
        messages.success(request, f'Pedido de {solicitacao.passageiro.nome} recusado.')
    else:
        messages.error(request, 'Ação inválida.')

    return redirect('minhas-caronas')


@login_required
def avaliar_usuario(request, id):
    '''Avaliar usuário: depois de uma carona aceita, cada um avalia o outro (1 a 5 estrelas).'''
    solicitacao = get_object_or_404(Solicitacao, id=id)
    trajeto = solicitacao.trajeto
    aluno = aluno_logado(request)

    # O passageiro avalia o motorista; o motorista avalia o passageiro.
    # Quem não participou da carona recebe 404, como se ela não existisse.
    if aluno == solicitacao.passageiro:
        avaliado = trajeto.aluno
    elif aluno == trajeto.aluno:
        avaliado = solicitacao.passageiro
    else:
        raise Http404

    # Só caronas que o motorista já aceitou
    if solicitacao.status != Solicitacao.ACEITA or avaliado == aluno:
        messages.error(request, 'Só dá para avaliar caronas aceitas.')
        return redirect('minhas-caronas')

    avaliacao = Avaliacao.objects.filter(solicitacao=solicitacao, avaliador=aluno).first()
    erro = None

    if request.method == 'POST' and avaliacao is None:
        estrelas = request.POST.get('estrelas', '')
        if estrelas in ['1', '2', '3', '4', '5']:
            comentario = request.POST.get('comentario', '').strip()
            destaques = request.POST.getlist('destaques')
            if destaques:
                # O modelo não tem campo para os destaques: eles entram no começo do comentário
                comentario = ('Destaques: ' + ', '.join(destaques) + '. ' + comentario).strip()
            # get_or_create com defaults: se a pessoa enviar duas vezes, vale a primeira avaliação
            Avaliacao.objects.get_or_create(
                solicitacao=solicitacao,
                avaliador=aluno,
                defaults={'avaliado': avaliado, 'estrelas': int(estrelas), 'comentario': comentario},
            )
            return redirect('avaliar-usuario', id=solicitacao.id)
        erro = 'Escolha uma nota de 1 a 5 estrelas.'

    return render(request, 'avaliar-usuario.html', {
        'trajeto': trajeto,
        'avaliado': avaliado,
        'avaliacao': avaliacao,
        'erro': erro,
    })


def csrf_falhou(request, reason=''):
    '''Formulário com o código de segurança (CSRF) vencido.
    Acontece quando a página foi aberta antes de um login, em outra aba, ou pelo Voltar.
    Em vez da página amarela "Forbidden (403)", recarrega a página de onde o formulário
    veio, já com um código novo: basta clicar de novo.
    Usa só o caminho da página (ex.: /trajeto/), porque no Codespaces o endereço
    público (…app.github.dev) é diferente do que o Django recebe (localhost:8000).'''
    caminho = urlparse(request.META.get('HTTP_REFERER', '')).path
    if caminho.startswith('/') and not caminho.startswith('//'):
        return redirect(caminho)
    return redirect('login')
