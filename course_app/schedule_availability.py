"""Application service for calculating available Course schedule slots."""

from datetime import date, time
from typing import Dict, List, Optional, Protocol, Set, Tuple

from rest_framework.request import Request

from course_app.models import Course, CourseSchedulePolicy, CourseSession


class ActiveEnrollmentReader(Protocol):
    def get_active_students(
        self,
        course_signature: str,
        request: Optional[Request] = None,
    ) -> List[Dict[str, str]]:
        ...


class CourseScheduleAvailabilityService:
    def __init__(self, enrollment_client: ActiveEnrollmentReader):
        self.enrollment_client = enrollment_client

    def get_available_slots(
        self,
        course: Course,
        requested_date: date,
        request: Optional[Request] = None,
    ) -> Tuple[CourseSchedulePolicy, List[Tuple[time, time]]]:
        policy = CourseSchedulePolicy.objects.get(pk=1)
        slots = (
            policy.daily_slots()
            if requested_date.weekday() in policy.working_days
            else []
        )
        sessions = list(
            CourseSession.objects.filter(session_date=requested_date)
        )
        sessions_in_slots = [
            session for session in sessions
            if any(
                session.start_time < slot_end
                and session.end_time > slot_start
                for slot_start, slot_end in slots
            )
        ]
        conflicting_courses = set()
        other_course_signatures = {
            session.course_id
            for session in sessions_in_slots
            if session.course_id != course.course_signature
        }
        if any(
            session.course_id == course.course_signature
            for session in sessions_in_slots
        ):
            conflicting_courses.add(course.course_signature)

        if other_course_signatures:
            course_students = self._active_student_ids(
                course.course_signature,
                request,
            )
            if course_students:
                for other_signature in sorted(other_course_signatures):
                    other_students = self._active_student_ids(
                        other_signature,
                        request,
                    )
                    if course_students.intersection(other_students):
                        conflicting_courses.add(other_signature)

        available_slots = [
            (slot_start, slot_end)
            for slot_start, slot_end in slots
            if not any(
                session.course_id in conflicting_courses
                and session.start_time < slot_end
                and session.end_time > slot_start
                for session in sessions_in_slots
            )
        ]
        return policy, available_slots

    def _active_student_ids(
        self,
        course_signature: str,
        request: Optional[Request],
    ) -> Set[str]:
        return {
            student['student_id']
            for student in self.enrollment_client.get_active_students(
                course_signature,
                request,
            )
        }
