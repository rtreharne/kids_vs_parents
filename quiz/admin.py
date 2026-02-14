from django.contrib import admin

from quiz.models import Game, GameQuestion, GameTurnState, PlayerState, Question, QuestionBuffer

admin.site.register(Game)
admin.site.register(PlayerState)
admin.site.register(Question)
admin.site.register(GameQuestion)
admin.site.register(QuestionBuffer)
admin.site.register(GameTurnState)
