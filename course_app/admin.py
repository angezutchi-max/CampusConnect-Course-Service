"""
Administration Django pour le Service des Cours.
"""

from django.contrib import admin
from course_app.models import (
    Course,
    CoursePerformanceRecord,
    CmmEvaluationRecord,
    OutboxEvent,
)


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = (
        'course_signature',
        'code',
        'title',
        'faculty_code',
        'academic_level',
        'credits',
        'max_capacity',
        'current_enrolled_count',
        'has_practical_score',
        'assigned_lecturer_name',
        'is_active',
    )
    list_filter = (
        'faculty_code',
        'academic_level',
        'semester',
        'has_practical_score',
        'is_active',
    )
    search_fields = ('course_signature', 'code', 'title', 'assigned_lecturer_name')
    ordering = ('faculty_code', 'academic_level', 'code')


@admin.register(CmmEvaluationRecord)
class CmmEvaluationAdmin(admin.ModelAdmin):
    list_display = (
        'course',
        'maturity_level',
        'evaluated_at',
    )
    list_filter = ('maturity_level', 'evaluated_at')
    search_fields = ('course__course_signature', 'evaluator_name')


@admin.register(CoursePerformanceRecord)
class CoursePerformanceAdmin(admin.ModelAdmin):
    list_display = (
        'course',
        'student_id',
        'continuous_assessment_score',
        'practical_score',
        'exam_score',
        'final_grade',
        'letter_grade',
        'pass_status',
        'updated_at',
    )
    list_filter = ('course', 'pass_status', 'letter_grade')
    search_fields = ('course__course_signature', 'student_id')


@admin.register(OutboxEvent)
class OutboxEventAdmin(admin.ModelAdmin):
    list_display = ('event_type', 'topic', 'status', 'created_at', 'published_at')
    list_filter = ('event_type', 'status')
    search_fields = ('event_type', 'payload')
